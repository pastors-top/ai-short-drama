"""The DiT checkpoint is read once into RAM and later tensor reads do not touch the file."""
import tempfile
from pathlib import Path
import torch
from safetensors.torch import save_file
from native_h3.reader import SafeReader, _RESIDENT_PAYLOADS


def test_slurp_matches_disk_and_survives_closing_the_file(tmp_path=None):
    torch.manual_seed(3)
    weight = torch.randn(64, 32)
    bias = torch.randn(64)
    path = Path(tmp_path) / 'checkpoint.safetensors'
    save_file({'blocks.0.weight': weight, 'blocks.0.bias': bias}, path)
    _RESIDENT_PAYLOADS.clear()
    with SafeReader(path) as disk:
        disk_weight = disk.get_slice('blocks.0.weight')[4:10].clone()
        disk_bias = disk.get_tensor('blocks.0.bias').clone()
    with SafeReader(path) as resident:
        resident.slurp()
        assert resident.resident_reused is False
        assert resident.resident_bytes > 0
        assert torch.equal(resident.get_slice('blocks.0.weight')[4:10], disk_weight)
        assert torch.equal(resident.get_tensor('blocks.0.bias'), disk_bias)
        resident.file.close()
        assert torch.equal(resident.get_tensor('blocks.0.weight'), weight)
        assert resident.read_bytes == 0
    with SafeReader(path) as again:
        again.slurp()
        assert again.resident_reused is True
        assert torch.equal(again.get_tensor('blocks.0.weight'), weight)
    _RESIDENT_PAYLOADS.clear()


def test_two_payloads_coexist(tmp_path=None):
    """A second checkpoint must not evict the first: the DiT and the text encoder share RAM."""
    torch.manual_seed(5)
    first_weight = torch.randn(48, 24)
    first_bias = torch.randn(48)
    second_weight = torch.randn(32, 16) + 100.0
    second_bias = torch.randn(32) + 100.0
    first = Path(tmp_path) / 'first.safetensors'
    second = Path(tmp_path) / 'second.safetensors'
    save_file({'blocks.0.weight': first_weight, 'blocks.0.bias': first_bias}, first)
    save_file({'blocks.0.weight': second_weight, 'blocks.0.bias': second_bias}, second)
    _RESIDENT_PAYLOADS.clear()
    with SafeReader(first) as retained:
        retained.slurp()
        assert retained.resident_reused is False
        assert torch.equal(retained.get_tensor('blocks.0.weight'), first_weight)
        with SafeReader(second) as other:
            other.slurp()
            assert other.resident_reused is False
            assert torch.equal(other.get_tensor('blocks.0.weight'), second_weight)
        assert torch.equal(retained.get_tensor('blocks.0.weight'), first_weight)
        assert torch.equal(retained.get_tensor('blocks.0.bias'), first_bias)
        assert len(_RESIDENT_PAYLOADS) == 2
    with SafeReader(first) as again:
        again.slurp()
        assert again.resident_reused is True
        assert torch.equal(again.get_tensor('blocks.0.weight'), first_weight)
    _RESIDENT_PAYLOADS.clear()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        test_slurp_matches_disk_and_survives_closing_the_file(Path(directory))
        test_two_payloads_coexist(Path(directory))
    print('PASS resident payload')
