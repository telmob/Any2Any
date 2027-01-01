"""Install Anytwo's declared general-chat usecase; chat is not a type handle."""
from api_clients import local_get,target_write,_segment,APIError

BUNDLE='system:general-chat/v1'

def ensure_chat(api,sid):
    base='/v1/spaces/'+_segment(sid)
    try:data=local_get(api.port,base+'/bundles/'+_segment(BUNDLE))
    except APIError as exc:
        if exc.status!=404:raise
        target_write(api,'/catalog/general-chat/setup',{'spaceId':sid})
        data=local_get(api.port,base+'/bundles/'+_segment(BUNDLE))
    root=(data.get('bundle') or {}).get('rootId')
    if not root:raise APIError('Target chat cannot be verified after creation')
    record=local_get(api.port,base+'/objects/'+_segment(root)).get('record',{})
    if ((record.get('type') or {}).get('layout') or {}).get('type')!='chat':
        raise APIError('Target chat cannot be verified after creation')
    return root
