import hashlib
import os
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
import test_app
import staging

app = test_app.app


def test_incremental():
    model = MagicMock()
    model.encode.return_value.tolist.side_effect = [[[1],[2]],[[3]],[[4]]]
    meta = dict(tenant_id='x',profile_id='p',embedding_model='m',preprocessing_version='v')
    with patch.dict(os.environ, KB_CACHE='1'):
        staging.vectors_for(model,['one','two'],meta)
        assert staging.vectors_for(model,['one','three'],meta)=={'one':[1],'three':[3]}
        assert model.encode.call_args.args[0]==['three']
        staging.clear_profile('x','p')
        assert staging.vectors_for(model,['one'],meta)=={'one':[4]}


def test_warm_cache_requires_current_snapshot_and_grant():
    grant = {hashlib.sha256(b'reader').hexdigest(): {'profiles':{'t':['p']},'operations':['query']}}
    scope = dict(generation=1,profile_version=1,snapshot='d'*64,embedding_model=app.MODEL_NAME,
                 contract_version='rag-chunks-v1',preprocessing_version='parent-retrieval-v3')
    body = dict(**scope, tenant_id='t',profile_id='p',query='test',mode='lexical',rerank=False)
    col = MagicMock()
    col.get.return_value = dict(ids=['1'],documents=['test'],metadatas=[dict(section='s',parent_text='test parent',parent_record_id='one')])
    state = {'t:p':scope}
    with patch.dict(os.environ,KB_CACHE='1'), patch.object(app,'GRANTS',grant), patch.object(
            app,'load_state',return_value=state), patch.object(app,'resources',return_value=(col,None)):
        client = TestClient(app.app)
        def request(data=body):
            return client.post('/v1/query',json=data,headers={'x-kb-api-key':'reader'})
        for _ in range(2):
            assert request().json()['results'][0]['text']=='test parent'
        assert col.get.call_count==1
        assert request(dict(body,tenant_id='foreign')).status_code==403
        scope['purged']=True
        assert request().status_code==404
        staging.clear_profile('t','p')
