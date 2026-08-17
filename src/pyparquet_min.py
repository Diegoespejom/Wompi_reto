"""
Escritor mínimo de archivos Apache Parquet en Python puro (sin dependencias externas).

Se implementa porque el entorno de ejecución no tiene acceso a internet para instalar
pyarrow/fastparquet. Este writer soporta el subconjunto necesario para el reto:
- Columnas planas (sin anidamiento), todas "required" (sin nulos).
- Tipos: INT32, INT64, DOUBLE, BYTE_ARRAY (UTF8/string).
- Encoding PLAIN, un único row group, sin compresión (UNCOMPRESSED).

Implementa a mano el "Thrift Compact Protocol" (usado por el footer de metadata de
Parquet) siguiendo la especificación pública de Apache Parquet/Thrift.

NOTA: En un entorno con acceso a internet, lo recomendable es usar pandas.to_parquet()
con el engine "pyarrow" (ver requirements.txt). Este módulo es un *fallback* controlado
para poder generar un archivo .parquet real y válido en este entorno restringido.
"""
import struct

# ---------------------------------------------------------------------------
# Thrift Compact Protocol - primitivas de escritura
# ---------------------------------------------------------------------------

_TTYPE_BOOLEAN_TRUE = 1
_TTYPE_BOOLEAN_FALSE = 2
_TTYPE_BYTE = 3
_TTYPE_I16 = 4
_TTYPE_I32 = 5
_TTYPE_I64 = 6
_TTYPE_DOUBLE = 7
_TTYPE_BINARY = 8
_TTYPE_LIST = 9
_TTYPE_SET = 10
_TTYPE_MAP = 11
_TTYPE_STRUCT = 12


def _zigzag(n: int) -> int:
    return (n << 1) ^ (n >> 63) if n < 0 else (n << 1)


def _zigzag32(n: int) -> int:
    return (n << 1) ^ (n >> 31) if n < 0 else (n << 1)


class TCompactWriter:
    def __init__(self):
        self.buf = bytearray()
        self._last_fid_stack = [0]

    def bytes(self) -> bytes:
        return bytes(self.buf)

    # --- varints ---
    def write_uvarint(self, value: int):
        v = value
        while True:
            b = v & 0x7F
            v >>= 7
            if v:
                self.buf.append(b | 0x80)
            else:
                self.buf.append(b)
                break

    def write_varint32(self, value: int):
        self.write_uvarint(_zigzag32(value) & 0xFFFFFFFF)

    def write_varint64(self, value: int):
        self.write_uvarint(_zigzag(value) & 0xFFFFFFFFFFFFFFFF)

    def write_double(self, value: float):
        self.buf += struct.pack('<d', value)

    def write_binary(self, data: bytes):
        self.write_uvarint(len(data))
        self.buf += data

    def write_string(self, s: str):
        self.write_binary(s.encode('utf-8'))

    # --- struct / field framing ---
    def struct_begin(self):
        self._last_fid_stack.append(0)

    def struct_end(self):
        self.buf.append(0x00)  # stop field
        self._last_fid_stack.pop()

    def field_header(self, fid: int, ttype: int):
        last = self._last_fid_stack[-1]
        delta = fid - last
        if 0 < delta <= 15:
            self.buf.append((delta << 4) | ttype)
        else:
            self.buf.append(ttype)
            self.write_varint32(fid)
        self._last_fid_stack[-1] = fid

    def write_bool_field(self, fid: int, value: bool):
        self.field_header(fid, _TTYPE_BOOLEAN_TRUE if value else _TTYPE_BOOLEAN_FALSE)

    def write_i32_field(self, fid: int, value: int):
        self.field_header(fid, _TTYPE_I32)
        self.write_varint32(value)

    def write_i64_field(self, fid: int, value: int):
        self.field_header(fid, _TTYPE_I64)
        self.write_varint64(value)

    def write_double_field(self, fid: int, value: float):
        self.field_header(fid, _TTYPE_DOUBLE)
        self.write_double(value)

    def write_string_field(self, fid: int, value: str):
        self.field_header(fid, _TTYPE_BINARY)
        self.write_string(value)

    def write_struct_field_begin(self, fid: int):
        self.field_header(fid, _TTYPE_STRUCT)
        self.struct_begin()

    def write_struct_field_end(self):
        self.struct_end()

    def write_list_field_begin(self, fid: int, elem_ttype: int, size: int):
        self.field_header(fid, _TTYPE_LIST)
        if size < 15:
            self.buf.append((size << 4) | elem_ttype)
        else:
            self.buf.append(0xF0 | elem_ttype)
            self.write_uvarint(size)


# ---------------------------------------------------------------------------
# Tipos Parquet
# ---------------------------------------------------------------------------
PARQUET_TYPE_INT32 = 1
PARQUET_TYPE_INT64 = 2
PARQUET_TYPE_DOUBLE = 5
PARQUET_TYPE_BYTE_ARRAY = 6

FIELD_REPETITION_REQUIRED = 0


def _encode_plain_values(ptype: int, values: list) -> bytes:
    out = bytearray()
    if ptype == PARQUET_TYPE_INT32:
        for v in values:
            out += struct.pack('<i', int(v))
    elif ptype == PARQUET_TYPE_INT64:
        for v in values:
            out += struct.pack('<q', int(v))
    elif ptype == PARQUET_TYPE_DOUBLE:
        for v in values:
            out += struct.pack('<d', float(v))
    elif ptype == PARQUET_TYPE_BYTE_ARRAY:
        for v in values:
            b = v.encode('utf-8') if isinstance(v, str) else bytes(v)
            out += struct.pack('<i', len(b))
            out += b
    else:
        raise ValueError(f"Tipo parquet no soportado: {ptype}")
    return bytes(out)


def _write_page_header(w: TCompactWriter, num_values: int, uncompressed_size: int, compressed_size: int):
    w.struct_begin()
    w.write_i32_field(1, 0)  # PageType.DATA_PAGE
    w.write_i32_field(2, uncompressed_size)
    w.write_i32_field(3, compressed_size)
    # DataPageHeader (field 5)
    w.write_struct_field_begin(5)
    w.write_i32_field(1, num_values)
    w.write_i32_field(2, 0)  # Encoding.PLAIN
    w.write_i32_field(3, 0)  # def level encoding: RLE(placeholder, unused - required field)
    w.write_i32_field(4, 0)  # rep level encoding
    w.write_struct_field_end()
    w.struct_end()


def write_parquet(path: str, columns: "list[tuple[str, int, list]]", num_rows: int):
    """
    columns: lista de (nombre_columna, parquet_type, lista_de_valores)
    """
    with open(path, 'wb') as f:
        f.write(b'PAR1')
        column_chunk_meta = []

        for name, ptype, values in columns:
            data_offset = f.tell()

            page_body = _encode_plain_values(ptype, values)
            hw = TCompactWriter()
            _write_page_header(hw, len(values), len(page_body), len(page_body))
            header_bytes = hw.bytes()

            f.write(header_bytes)
            f.write(page_body)

            total_compressed = len(header_bytes) + len(page_body)
            column_chunk_meta.append({
                'name': name,
                'type': ptype,
                'num_values': len(values),
                'data_page_offset': data_offset,
                'total_compressed_size': total_compressed,
                'total_uncompressed_size': total_compressed,
            })

        footer_start = f.tell()

        fw = TCompactWriter()
        fw.struct_begin()  # FileMetaData
        fw.write_i32_field(1, 1)  # version

        # schema: list<SchemaElement>
        fw.write_list_field_begin(2, _TTYPE_STRUCT, len(columns) + 1)
        # root element
        fw.struct_begin()
        fw.write_i32_field(5, len(columns))  # num_children
        fw.write_string_field(4, 'schema')   # name
        fw.struct_end()
        for name, ptype, values in columns:
            fw.struct_begin()
            fw.write_i32_field(1, ptype)                      # type
            fw.write_i32_field(3, FIELD_REPETITION_REQUIRED)  # repetition_type
            fw.write_string_field(4, name)                    # name
            fw.struct_end()

        fw.write_i64_field(3, num_rows)  # num_rows

        # row_groups: list<RowGroup> (un solo row group)
        fw.write_list_field_begin(4, _TTYPE_STRUCT, 1)
        fw.struct_begin()  # RowGroup

        fw.write_list_field_begin(1, _TTYPE_STRUCT, len(column_chunk_meta))
        for meta in column_chunk_meta:
            fw.struct_begin()  # ColumnChunk
            fw.write_i64_field(2, meta['data_page_offset'])  # file_offset
            fw.write_struct_field_begin(3)  # meta_data (ColumnMetaData)
            fw.write_i32_field(1, meta['type'])  # type
            fw.write_list_field_begin(2, _TTYPE_I32, 1)  # encodings
            fw.write_varint32(0)  # PLAIN
            fw.write_list_field_begin(3, _TTYPE_BINARY, 1)  # path_in_schema
            fw.write_string(meta['name'])
            fw.write_i32_field(4, 0)  # codec UNCOMPRESSED
            fw.write_i64_field(5, meta['num_values'])
            fw.write_i64_field(6, meta['total_uncompressed_size'])
            fw.write_i64_field(7, meta['total_compressed_size'])
            fw.write_i64_field(9, meta['data_page_offset'])  # data_page_offset
            fw.write_struct_field_end()  # end meta_data
            fw.struct_end()  # end ColumnChunk

        total_size = sum(m['total_compressed_size'] for m in column_chunk_meta)
        fw.write_i64_field(2, total_size)       # total_byte_size
        fw.write_i64_field(3, num_rows)         # num_rows
        fw.struct_end()  # end RowGroup

        fw.write_string_field(6, 'wompi-reto-tecnico-pure-python-writer')  # created_by
        fw.struct_end()  # end FileMetaData

        footer_bytes = fw.bytes()
        f.write(footer_bytes)
        f.write(struct.pack('<I', len(footer_bytes)))
        f.write(b'PAR1')
