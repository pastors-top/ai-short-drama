import hashlib
import pytest
from native_h3 import runtime

def test_identity_cache_rechecks_changed_files(tmp_path, monkeypatch):
    p=tmp_path/'weight.safetensors';p.write_bytes(b'one')
    sha=hashlib.sha256(b'one').hexdigest()
    monkeypatch.setattr(runtime,'WEIGHTS',{'model_path':(p.name,sha)})
    runtime._VERIFIED_IDENTITIES.clear()
    original=runtime.hashlib.file_digest; calls=[]
    def digest(*args,**kwargs):
        calls.append(1);return original(*args,**kwargs)
    monkeypatch.setattr(runtime.hashlib,'file_digest',digest)
    assert runtime.verify_weights({'model_path':p})['model_path']['sha256']==sha
    runtime.verify_weights({'model_path':p}); assert len(calls)==1
    p.write_bytes(b'two changed')
    with pytest.raises(ValueError, match='SHA-256 mismatch|changed during verification'):
        runtime.verify_weights({'model_path':p})
    assert len(calls)==2
