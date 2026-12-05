import hashlib
import io
import uuid
import pytest
from PIL import Image
import h3_contract as contract

def test_reference_order_identity_and_tampering(tmp_path):
    project,taskid=[str(uuid.uuid4()) for _ in range(2)]
    refs=[];assets={}
    for role in ('character','scene'):
        asset=str(uuid.uuid4()); folder=tmp_path/'assets'/project/asset;folder.mkdir(parents=True)
        image=Image.new('RGB',(32,32),'red' if role=='character' else 'blue')
        image.save(folder/'1.png'); data=(folder/'1.png').read_bytes(); sha=hashlib.sha256(data).hexdigest()
        refs.append({'assetId':asset,'sha256':sha,'role':role,'label':role})
        assets[asset]={'objectKey':f'assets/{project}/{asset}/1.png','sha256':sha,'sizeBytes':len(data),'mediaType':'image/png'}
    task={'projectId':project,'id':taskid,'attempt':1,'parameters':{'prompt':'test','width':32,'height':32,'frames':22,'fps':24,'steps':8,'seed':1,'referenceImages':refs},'inputManifest':{'projectId':project,'assets':assets}}
    got=contract.verified_reference_images(task,tmp_path)
    assert [item[0]['pictureOrdinal'] for item in got] == [1,2]
    assert [item[0]['role'] for item in got] == ['character','scene']
    assert got[0][1].getpixel((0,0))==(255,0,0) and got[1][1].getpixel((0,0))==(0,0,255)
    folder=tmp_path/assets[refs[0]['assetId']]['objectKey']; data=bytearray(folder.read_bytes());data[-1]^=1;folder.write_bytes(data)
    with pytest.raises(contract.VideoError,match='hash mismatch'):contract.verified_reference_images(task,tmp_path)

def test_reject_mixed_keyframes():
    project=str(uuid.uuid4());asset=str(uuid.uuid4())
    task={'projectId':project,'id':str(uuid.uuid4()),'attempt':1,'parameters':{'prompt':'test','width':32,'height':32,'frames':22,'fps':24,'steps':8,'seed':1,'firstFrameAssetId':asset,'referenceImages':[{'assetId':asset,'sha256':'0'*64,'role':'character','label':'boy'}]}}
    with pytest.raises(contract.VideoError,match='hybrid'):contract.validate_task(task)
