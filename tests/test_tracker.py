import csv
import numpy as np
import pytest
from nanomed.core import Settings,Linker,measurements,generate_synthetic,analyze,benchmark

@pytest.mark.parametrize('polarity',['bright','dark'])
def test_synthetic(tmp_path,polarity):
    source=generate_synthetic(tmp_path,particles=6,frames=60,seed=42,polarity=polarity)
    result=analyze(source,tmp_path,Settings(polarity=polarity,um_per_px=.5),render=False)
    b=benchmark(tmp_path/'ground_truth.csv',tmp_path/'tracks.csv')
    assert result['tracks']==6 and result['unit']=='μm/s'
    assert b['recall']>.99 and b['precision']>.99 and b['position_rmse_px']<1 and b['id_switches']==0

def test_gap_speed_and_units():
    s=Settings(max_gap=2,max_step=10,um_per_px=.5)
    l=Linker(s)
    l.update(0,np.array([[0.,0.]]));l.update(1,np.array([[3.,4.]]));l.update(2,np.empty((0,2)));l.update(3,np.array([[9.,12.]]))
    obs,summary=measurements(l.tracks,10,.5)
    assert len(l.tracks)==1 and obs[-1]['gap_frames']==2
    assert obs[-1]['speed_px_s']==50 and obs[-1]['speed_um_s']==25
    assert summary[0]['mean_speed_um_s']==25

def test_no_false_calibration():
    obs,summaries=measurements({1:[(0,np.array([0,0])),(1,np.array([3,4]))]},20,0)
    assert obs[-1]['speed_px_s']==100 and obs[-1]['speed_um_s']==''
    assert summaries[0]['mean_speed_um_s']==''

def test_validation():
    with pytest.raises(ValueError): Settings(min_area=100,max_area=10).validate()
    with pytest.raises(ValueError): Settings(um_per_px=float('nan')).validate()

def test_http_endpoints(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    import nanomed.app as web
    monkeypatch.setattr(web,'DATA',tmp_path)
    with TestClient(web.app) as client:
        assert client.get('/').status_code==200
        assert client.get('/static/app.js').status_code==200
        response=client.post('/api/demo',data={'particles':3,'frames':30,'fps':20,'seed':42})
        assert response.status_code==200,response.text
        data=response.json();assert data['tracks']==3 and data['benchmark']['recall']>.99
        assert client.get('/api/files/'+data['job_id']+'/results.zip').content[:2]==b'PK'
        assert client.get('/api/files/'+data['job_id']+'/annotated.mp4').status_code==200
        assert client.get('/api/files/'+data['job_id']+'/synthetic.avi').status_code==404
        with (tmp_path/data['job_id']/'synthetic.avi').open('rb') as f:
            upload=client.post('/api/analyze',files={'video':('test.avi',f,'video/x-msvideo')})
        assert upload.status_code==200,upload.text
        assert upload.json()['tracks']==3
        assert client.post('/api/demo',data={'particles':99}).status_code==400
        assert client.post('/api/analyze',files={'video':('bad.exe',b'bad')}).status_code==400
