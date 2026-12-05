"""ResidentReader returns the same linear result as a disk read, and reads once."""
import json
import tempfile
from pathlib import Path
import torch
from safetensors.torch import save_file
from native_h3.quantization import linear, rotate
from native_h3.reader import ResidentReader, SafeReader


def _metadata(value):
    return torch.tensor(list(json.dumps(value).encode()), dtype=torch.uint8)


def test_resident_reader_matches_disk_and_reads_once(tmp_path=None):
    torch.manual_seed(4)
    weight = torch.randint(-25, 25, (7, 16), dtype=torch.int8)
    scale = torch.rand((7, 1))
    bias = torch.randn(7)
    x = torch.randn(2, 16)
    path = Path(tmp_path) / 'weights.safetensors'
    save_file({
        'layer.weight': weight,
        'layer.weight_scale': scale,
        'layer.bias': bias,
        'layer.comfy_quant': _metadata({'format': 'int8_tensorwise', 'convrot': True, 'convrot_groupsize': 16}),
        'other.weight': torch.zeros(2, 2),
    }, path)
    with SafeReader(path) as raw:
        direct = linear(raw, 'layer', x, bias, chunk_rows=3)
        read_before = raw.read_bytes
        resident = ResidentReader(raw, 'cpu')
        loaded = resident.preload(['layer'])
        read_after_preload = raw.read_bytes
        cached = linear(resident, 'layer', x, bias, chunk_rows=3)
        cached_again = linear(resident, 'layer', x, resident.get_tensor('layer.bias'), chunk_rows=3)
        assert loaded == 4
        assert read_after_preload > read_before
        assert raw.read_bytes == read_after_preload
        assert 'other.weight' not in resident._cache
        torch.testing.assert_close(cached, direct, rtol=0, atol=0)
        torch.testing.assert_close(cached_again, direct, rtol=0, atol=0)
        torch.testing.assert_close(direct, torch.nn.functional.linear(rotate(x, 16), weight.float() * scale, bias))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        test_resident_reader_matches_disk_and_reads_once(Path(directory))
    print('PASS resident reader')
