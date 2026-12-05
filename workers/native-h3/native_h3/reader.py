"""Offline safetensors reader using bounded file reads, avoiding Windows mmap faults."""
import json
import math
import os
import struct
import time
import torch

# Several checkpoints stay resident at once so the DiT (about 21 GB) and the H3 text encoder
# (about 15 GB) can coexist in RAM. The cap only evicts, in insertion order, when it is exceeded.
_RESIDENT_PAYLOADS = {}
_RESIDENT_LIMIT_BYTES = 46 * 1000**3

_DTYPES = {'F8_E4M3': torch.float8_e4m3fn, 'F64': torch.float64, 'F32': torch.float32, 'F16': torch.float16,
           'BF16': torch.bfloat16, 'I64': torch.int64, 'I32': torch.int32,
           'I16': torch.int16, 'I8': torch.int8, 'U8': torch.uint8,
           'BOOL': torch.bool}


class TensorSlice:
    def __init__(self, reader, key): self.reader, self.key = reader, key
    def get_shape(self): return self.reader.header[self.key]['shape']
    def get_dtype(self): return self.reader.header[self.key]['dtype']
    def __getitem__(self, index):
        # Contiguous slices of the leading dimension, useful for large projections.
        if isinstance(index, tuple):
            if any(x != slice(None) for x in index[1:]):
                raise ValueError('only leading dimension slices supported')
            index = index[0]
        shape = self.get_shape()
        if not shape or not isinstance(index, slice):
            raise ValueError('expected a slice of a non-scalar tensor')
        start, stop, step = index.indices(shape[0])
        if step != 1: raise ValueError('slice step must be one')
        return self.reader._read(self.key, start, stop)


class ResidentSlice:
    """Leading-dimension view of a tensor that already lives on the target device."""

    def __init__(self, tensor, shape):
        self._tensor, self._shape = tensor, list(shape)

    def get_shape(self):
        return self._shape

    def get_dtype(self):
        return self._tensor.dtype

    def __getitem__(self, index):
        if isinstance(index, tuple):
            if any(x != slice(None) for x in index[1:]):
                raise ValueError('only leading dimension slices supported')
            index = index[0]
        if not self._shape or not isinstance(index, slice):
            raise ValueError('expected a slice of a non-scalar tensor')
        start, stop, step = index.indices(self._shape[0])
        if step != 1:
            raise ValueError('slice step must be one')
        return self._tensor[start:stop]


class ResidentReader:
    """Read each tensor from an underlying reader once and keep the copy on device.

    Quantized VAE linears otherwise re-read the same weights from disk on every
    tiled decoder call. The cached tensor owns its storage, so a memory-mapped
    or frombuffer source can be released after the first read.
    """

    def __init__(self, reader, device):
        self._reader = reader
        self.device = torch.device(device)
        self._cache = {}
        self._keys = None

    def keys(self):
        if self._keys is None:
            self._keys = self._reader.keys()
        return self._keys

    def get_tensor(self, name):
        tensor = self._cache.get(name)
        if tensor is None:
            loaded = self._reader.get_tensor(name)
            tensor = loaded.to(self.device)
            if tensor.data_ptr() == loaded.data_ptr():
                tensor = tensor.clone()
            self._cache[name] = tensor
        return tensor

    def get_slice(self, name):
        return ResidentSlice(self.get_tensor(name), self._reader.get_slice(name).get_shape())

    def preload(self, prefixes):
        names = [key for key in self.keys() if any(key.startswith(prefix + '.') for prefix in prefixes)]
        for name in names:
            self.get_tensor(name)
        return len(names)


def _read_payload(file, data_start, nbytes):
    """One sequential read into a CPU tensor. Random per-tensor reads of the 21 GB DiT are the slow part."""
    payload = torch.empty(nbytes, dtype=torch.uint8)
    view = memoryview(payload.numpy())
    file.seek(data_start)
    offset = 0
    chunk = 32 * 1024 * 1024
    while offset < nbytes:
        read = file.readinto(view[offset:offset + chunk])
        if not read:
            raise OSError('short resident checkpoint read')
        offset += read
    return payload


def _evict_for(nbytes):
    """Drop oldest resident payloads until one more of nbytes fits under the cap. Never raises."""
    total = sum(payload.numel() for payload in _RESIDENT_PAYLOADS.values())
    for key in list(_RESIDENT_PAYLOADS):
        if total + nbytes <= _RESIDENT_LIMIT_BYTES:
            break
        total -= _RESIDENT_PAYLOADS.pop(key).numel()


def release_payload(path):
    """Forget the resident copy of one checkpoint so its memory can be reclaimed."""
    target = os.path.normcase(os.path.abspath(path))
    for key in list(_RESIDENT_PAYLOADS):
        if key[0] == target:
            del _RESIDENT_PAYLOADS[key]
            return True
    return False


class SafeReader:
    def __init__(self, path, framework='pt', device='cpu'):
        if framework != 'pt' or device != 'cpu': raise ValueError('CPU PyTorch reader only')
        self.path = os.path.abspath(path)
        self.file = open(path, 'rb')
        self._small_cache = {}
        self._payload = None
        self.resident_bytes = 0
        self.resident_seconds = 0.0
        self.resident_reused = False
        self.read_bytes = 0
        self.read_seconds = 0.0
        self.profile_events = []
        try:
            self.file.seek(0, 2); self.length = self.file.tell(); self.file.seek(0)
            raw = self.file.read(8)
            if len(raw) != 8: raise ValueError('short safetensors header')
            length = struct.unpack('<Q', raw)[0]
            if length > 100 * 1024 * 1024 or 8 + length > self.length: raise ValueError('invalid safetensors header size')
            self.header = json.loads(self.file.read(length))
            self.data_start = 8 + length
            self._metadata = self.header.pop('__metadata__', None)
            for name, item in self.header.items():
                dtype = _DTYPES.get(item['dtype'])
                if dtype is None: raise ValueError('unsupported tensor dtype ' + item['dtype'])
                start, end = item['data_offsets']; shape = item['shape']
                if (not isinstance(start, int) or not isinstance(end, int) or start < 0 or end < start
                    or end + self.data_start > self.length or any(type(n) is not int or n < 0 for n in shape)
                    or end-start != math.prod(shape) * torch.empty((), dtype=dtype).element_size()):
                    raise ValueError('invalid tensor layout: ' + name)
        except BaseException:
            self.file.close(); raise
    def keys(self): return list(self.header)
    def metadata(self): return self._metadata

    def slurp(self):
        """Keep the data section in RAM for the life of this process.

        Later tensor reads do not touch the file. A second loader of the same
        unchanged checkpoint reuses the first copy instead of reading it again.
        """
        if self._payload is not None:
            return
        nbytes = self.length - self.data_start
        stat = os.fstat(self.file.fileno())
        key = (os.path.normcase(self.path), stat.st_size, stat.st_mtime_ns)
        started = time.perf_counter()
        payload = _RESIDENT_PAYLOADS.get(key)
        if payload is None or payload.numel() != nbytes:
            _evict_for(nbytes)
            payload = _read_payload(self.file, self.data_start, nbytes)
            _RESIDENT_PAYLOADS[key] = payload
            self.resident_reused = False
        else:
            self.resident_reused = True
        self.resident_seconds = time.perf_counter() - started
        self.resident_bytes = nbytes
        self._payload = payload

    def get_slice(self, name): return TensorSlice(self, name)
    def get_tensor(self, name):
        item = self.header[name]
        length = item['data_offsets'][1] - item['data_offsets'][0]
        if length <= 1024 * 1024:
            if name not in self._small_cache:
                self._small_cache[name] = self._read(name)
            return self._small_cache[name]
        return self._read(name)
    def _read(self, name, start=None, stop=None):
        item = self.header[name]; shape = item['shape']; dtype = _DTYPES[item['dtype']]
        begin, end = item['data_offsets']
        if start is not None:
            row_bytes = math.prod(shape[1:]) * torch.empty((), dtype=dtype).element_size()
            begin += start * row_bytes; end = begin + (stop-start)*row_bytes
            shape = [stop-start] + shape[1:]
        if self._payload is not None:
            return self._view(begin, end, dtype, shape)
        started = time.perf_counter()
        self.file.seek(self.data_start + begin)
        data = bytearray(self.file.read(end-begin))
        self.read_seconds += time.perf_counter() - started
        self.read_bytes += len(data)
        if len(data) != end-begin: raise OSError('short tensor read: ' + name)
        if not data: return torch.empty(shape, dtype=dtype)
        return torch.frombuffer(data, dtype=dtype).reshape(shape)

    def _view(self, begin, end, dtype, shape):
        flat = self._payload[begin:end]
        if flat.numel() == 0:
            return torch.empty(shape, dtype=dtype)
        element = torch.empty((), dtype=dtype).element_size()
        if flat.data_ptr() % element:
            copied = bytearray(flat.numpy().tobytes())
            return torch.frombuffer(copied, dtype=dtype).reshape(shape)
        return flat.view(dtype).reshape(shape)
    def close(self):
        if self.file is not None:
            self.file.close()
            self.file = None
    def __enter__(self): return self
    def __exit__(self, *args): self.close()
