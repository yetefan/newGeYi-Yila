from urllib.request import build_opener, ProxyHandler, Request
from collections import deque
from contextlib import ExitStack
from http.client import HTTPException
import hashlib
from tempfile import TemporaryDirectory
import time
from time import sleep
import json
import logging
from pathlib import Path
import re
from ..context.forwards import segments
from ..presentation.renderer import escape_message_text
from .reactions import ReactionClient

LOG = logging.getLogger(__name__)


class UploadRejected(OSError):
    """LLBot explicitly reported a failed send."""


def compact_page(source,dest):
    """Make a temporary reading copy only on the last attempt."""
    from io import BytesIO
    from PIL import Image
    limit = 500 * 1024
    with Image.open(source) as opened:
        image = opened.convert('RGB')
    for scale in (1, .9, .8, .7):
        frame = image if scale == 1 else image.resize(
            tuple(max(1,round(n*scale)) for n in image.size), Image.Resampling.LANCZOS)
        for quality in (92,85,78):
            buf = BytesIO()
            frame.save(buf,'JPEG',quality=quality,optimize=True)
            data = buf.getvalue()
            if len(data) <= limit:
                break
        if len(data) <= limit:
            break
    if len(data) >= source.stat().st_size:
        return source
    dest.write_bytes(data)
    return dest


class MediaSender:
    def __init__(self, runtime):
        self.r = runtime

    def say(self,msg,text):
        self.r.reply(msg,escape_message_text(text))

    def image_hd(self,msg,*paths):
        return self.image(msg,*paths,preserve=True)

    def image(self,msg,*paths,preserve=False,mention_sender=False):
        originals = tuple(path.absolute() for path in paths)
        if not originals or any(not p.is_file() or not p.stat().st_size for p in originals):
            raise OSError('missing image')
        target = int(msg.session.target_id)
        if msg.is_group:
            action,recipient = 'send_group_msg',{'group_id':target}
        else:
            action,recipient = 'send_private_msg',{'user_id':target}
        started = int(time.time())
        with ExitStack() as stack:
            for attempt,delay in enumerate((10,30,0),1):
                batch = originals
                if attempt == 3 and not preserve:
                    folder = Path(stack.enter_context(TemporaryDirectory(
                        prefix='press-retry-',dir=originals[0].parent)))
                    batch = tuple(compact_page(p,folder/f'{i}.jpg') for i,p in enumerate(originals))
                segments = [{'type':'image','data':{'file':p.as_uri()}} for p in batch]
                if mention_sender and msg.is_group:
                    segments.insert(0,{'type':'at','data':{'qq':str(msg.sender_id)}})
                try:
                    self.send_images(action,dict(recipient,message=segments))
                    return
                except (OSError,ValueError,HTTPException) as exc:
                    rejected = isinstance(exc, UploadRejected)
                    if rejected:
                        LOG.warning('LLBot 第 %s 次发图被拒',attempt)
                    else:
                        LOG.warning('LLBot 第 %s 次发图回执不明 (%s)',attempt,type(exc).__name__)
                    if delay:
                        sleep(delay)
                    if rejected and not mention_sender:
                        if not delay:
                            raise
                        continue
                    # Card images: even an explicit rejection may precede a late delivery.
                    # A history miss cannot establish that the group did not receive it.
                    try:
                        delivered = self.delivered(msg,recipient,started,originals,batch,check_sender=mention_sender)
                    except Exception:
                        raise TimeoutError('cannot confirm delivery') from None
                    if delivered:
                        LOG.info('图片服务从 LLBot 历史确认图片送达')
                        return
                    if mention_sender:
                        # A negative history query cannot disprove a delayed delivery.
                        raise TimeoutError('card receipt uncertain, not resending') from exc
                    if not delay:
                        raise TimeoutError('unconfirmed final send') from exc

    def delivered(self,msg,recipient,started,originals,batch,*,check_sender=False):
        action = 'get_group_msg_history' if msg.is_group else 'get_friend_msg_history'
        rows = self.llbot(action,dict(recipient,count=100),12)['messages']
        bot = getattr(getattr(msg.event,'bot_info',None),'id',None)
        if not bot:
            bot = self.llbot('get_login_info',{},8)['user_id']
        expected = {tuple(hashlib.md5(p.read_bytes()).hexdigest() for p in pages)
                    for pages in {originals,batch}}
        uncertain = False
        for row in rows:
            if int(row['time']) < started or str(row.get('user_id')) != str(bot):
                continue
            if msg.is_group and str(row.get('group_id')) != str(recipient['group_id']):
                continue
            parts = list(segments(row['message']))
            if check_sender and msg.is_group:
                mentions = [str(d.get('qq') or d.get('id')) for kind,d in parts if kind=='at']
                if str(msg.sender_id) not in mentions:
                    continue
            images = [d for kind,d in parts if kind=='image']
            if len(images) != len(batch):
                continue
            keys = tuple(str(d.get('md5') or d.get('file','')).split('.')[0].lower() for d in images)
            if keys in expected:
                return True
            if not all(re.fullmatch('[a-f0-9]{32}',key) for key in keys):
                uncertain = True
        if uncertain or (len(rows)>=100 and min(int(row['time']) for row in rows)>started):
            raise TimeoutError('incomplete history')
        return False

    def llbot(self,action,payload,timeout):
        cfg = self.r.config
        endpoint = ReactionClient(cfg)._url()
        if not endpoint:
            raise OSError('LLBot endpoint missing')
        url = endpoint.replace('/set_msg_emoji_like','/'+action,1)
        token = cfg.get('reaction_access_token' if cfg.get('reaction_http_url')
                        else 'voice_onebot_access_token')
        headers = {'Content-Type':'application/json'}
        if token:
            headers['Authorization'] = 'Bearer '+token
        req = Request(url,json.dumps(payload).encode('utf-8'),headers)
        with build_opener(ProxyHandler({})).open(req,timeout=timeout) as response:
            result = json.load(response)
        if not isinstance(result,dict) or 'retcode' not in result:
            raise TimeoutError('invalid LLBot response')
        if result.get('retcode') != 0 or result.get('status') == 'failed':
            raise UploadRejected('LLBot rejected request')
        return result.get('data')

    def send_images(self,action,payload):
        data = self.llbot(action,payload,120)
        mid = data.get('message_id') if isinstance(data,dict) else None
        if mid in (None,0,'0',''):
            raise TimeoutError('missing message id')
        LOG.info('图片服务 LLBot 发图完成 | pages=%s msg=%s',len(payload['message']),mid)

