"""Lector mínimo (solo para validar el writer) - Thrift Compact Protocol."""
import struct
import sys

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


def _unzigzag(v):
    return (v >> 1) ^ -(v & 1)


class Reader:
    def __init__(self, data, pos=0):
        self.data = data
        self.pos = pos

    def read_uvarint(self):
        result = 0
        shift = 0
        while True:
            b = self.data[self.pos]
            self.pos += 1
            result |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
        return result

    def read_varint(self):
        return _unzigzag(self.read_uvarint())

    def read_double(self):
        v = struct.unpack_from('<d', self.data, self.pos)[0]
        self.pos += 8
        return v

    def read_binary(self):
        n = self.read_uvarint()
        b = self.data[self.pos:self.pos + n]
        self.pos += n
        return b

    def read_struct(self):
        fields = {}
        last_fid = 0
        while True:
            header = self.data[self.pos]
            self.pos += 1
            if header == 0:
                break
            delta = (header & 0xF0) >> 4
            ttype = header & 0x0F
            if delta == 0:
                fid = self.read_varint()
            else:
                fid = last_fid + delta
            last_fid = fid

            if ttype in (_TTYPE_BOOLEAN_TRUE, _TTYPE_BOOLEAN_FALSE):
                val = ttype == _TTYPE_BOOLEAN_TRUE
            elif ttype == _TTYPE_I32:
                val = self.read_varint()
            elif ttype == _TTYPE_I64:
                val = self.read_varint()
            elif ttype == _TTYPE_DOUBLE:
                val = self.read_double()
            elif ttype == _TTYPE_BINARY:
                val = self.read_binary()
            elif ttype == _TTYPE_STRUCT:
                val = self.read_struct()
            elif ttype == _TTYPE_LIST:
                sizetype = self.data[self.pos]
                self.pos += 1
                size = (sizetype & 0xF0) >> 4
                elem_type = sizetype & 0x0F
                if size == 15:
                    size = self.read_uvarint()
                items = []
                for _ in range(size):
                    if elem_type == _TTYPE_STRUCT:
                        items.append(self.read_struct())
                    elif elem_type == _TTYPE_I32:
                        items.append(self.read_varint())
                    elif elem_type == _TTYPE_BINARY:
                        items.append(self.read_binary())
                    else:
                        raise ValueError(f"list elem type {elem_type} not handled")
                val = items
            else:
                raise ValueError(f"ttype {ttype} not handled")

            fields.setdefault(fid, []).append(val)
        return fields


def check(path):
    with open(path, 'rb') as f:
        data = f.read()
    assert data[:4] == b'PAR1', 'magic inicial inválida'
    assert data[-4:] == b'PAR1', 'magic final inválida'
    footer_len = struct.unpack('<I', data[-8:-4])[0]
    footer_start = len(data) - 8 - footer_len
    r = Reader(data, footer_start)
    meta = r.read_struct()
    version = meta[1][0]
    schema = meta[2][0]
    num_rows = meta[3][0]
    row_groups = meta[4][0]
    print('version:', version)
    print('num_rows (metadata):', num_rows)
    print('num schema elements:', len(schema))
    for se in schema:
        name = se.get(4, [b''])[0]
        if isinstance(name, bytes):
            name = name.decode('utf-8')
        print('  schema elem:', name, 'fields=', se)
    print('num row groups:', len(row_groups))
    rg = row_groups[0]
    cols = rg[1][0]
    print('num columns in row group:', len(cols))
    total_values = None
    for c in cols:
        md = c[3][0]
        colname = md[3][0][0]
        if isinstance(colname, bytes):
            colname = colname.decode('utf-8')
        nvals = md[5][0]
        print('  col:', colname, 'num_values=', nvals, 'type=', md[1][0])
    print('OK: estructura de metadata parquet parseada correctamente')


if __name__ == '__main__':
    check(sys.argv[1])
