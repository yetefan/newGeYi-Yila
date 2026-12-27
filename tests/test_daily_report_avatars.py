"""Offline avatar-cache checks; never use real QQ accounts or network."""
from io import BytesIO
from PIL import Image
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
if 'newGeYi' not in sys.modules:
    package = types.ModuleType('newGeYi')
    package.__path__ = [str(ROOT)]
    sys.modules['newGeYi'] = package
from newGeYi.presentation.daily_report_avatars import AvatarCache, CACHE_SECONDS, MAX_BYTES, _NoRedirect  # noqa: E402 - load plugin after isolated test setup

# All HTTP responses below are in-memory fixtures; the opener is always mocked.
ID = '10000'
URL = 'https://q1.qlogo.cn/g?b=qq&nk=10000&s=100'

def picture():
    out = BytesIO()
    Image.new('RGBA',(240,160),(20,30,40,255)).save(out,format='PNG')
    return out.getvalue()

class Response(BytesIO):
    def __init__(self, data, headers=None, url=URL):
        super().__init__(data)
        self.headers = headers or {}
        self.url = url
        self.read_sizes=[]
    def geturl(self): return self.url
    def read(self,size=-1):
        self.read_sizes.append(size)
        return super().read(size)

class AvatarTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = AvatarCache(self.tmp.name)
        self.cache._opener = Mock()
        self.cache._opener.open.return_value=Response(picture())
        self.path=Path(self.tmp.name)/'10000.png'

    def test_download_converts_rgb_and_fresh_cache_avoids_network(self):
        result=self.cache.get(ID)
        self.assertEqual(str(self.path.resolve()),result)
        with Image.open(result) as img:
            self.assertEqual(('PNG','RGB',(128,128)),(img.format,img.mode,img.size))
        request=self.cache._opener.open.call_args.args[0]
        self.assertEqual(URL,request.full_url)
        self.assertEqual(4,self.cache._opener.open.call_args.kwargs['timeout'])
        self.assertEqual(result,self.cache.get(ID))
        self.assertEqual(1,self.cache._opener.open.call_count)
        self.assertEqual(['10000.png'],[p.name for p in Path(self.tmp.name).iterdir()])

    def test_invalid_id_does_not_touch_network_or_files(self):
        for invalid in ['../foo','1&nk=2','1?x=y','http://evil.test','１２３','١٢٣','0','01',
                        '', ' 10000', '10000\n','9'*21,None,10000]:
            self.assertEqual('',self.cache.get(invalid),repr(invalid))
        self.cache._opener.open.assert_not_called()
        self.assertFalse(list(Path(self.tmp.name).iterdir()))

    def test_stale_cache_refresh_and_failure_fallback(self):
        self.assertTrue(self.cache.get(ID))
        stale=1_000_000
        os.utime(self.path,(stale,stale))
        self.cache._opener.open.side_effect=TimeoutError('offline')
        with patch('newGeYi.presentation.daily_report_avatars.time.time',return_value=stale+CACHE_SECONDS):
            self.assertEqual(str(self.path.resolve()),self.cache.get(ID))
        self.assertEqual(stale,self.path.stat().st_mtime)
        self.cache._opener.open.side_effect=None
        self.cache._opener.open.return_value=Response(picture())
        self.assertEqual(str(self.path.resolve()),self.cache.get(ID))
        self.assertGreater(self.path.stat().st_mtime,stale)

    def test_network_failure_without_cache_returns_empty(self):
        self.cache._opener.open.side_effect=OSError('offline')
        self.assertEqual('',self.cache.get(ID))
        self.assertFalse(self.path.exists())

    def test_declared_oversize_not_read(self):
        response=Response(b'',{'Content-Length':str(MAX_BYTES+1)})
        self.cache._opener.open.return_value=response
        self.assertEqual('',self.cache.get(ID))
        self.assertEqual([],response.read_sizes)

    def test_stream_oversize_bounded_even_without_content_length(self):
        response=Response(b'x'*(MAX_BYTES+5))
        self.cache._opener.open.return_value=response
        self.assertEqual('',self.cache.get(ID))
        self.assertTrue(all(0 < n <= 65536 for n in response.read_sizes))
        self.assertEqual(MAX_BYTES+1,sum(response.read_sizes))
        self.assertFalse(self.path.exists())

    def test_corrupt_data_and_corrupt_cache_return_empty(self):
        self.path.write_bytes(b'invalid cached image')
        self.cache._opener.open.return_value=Response(b'not an image')
        self.assertEqual('',self.cache.get(ID))
        self.assertEqual(b'invalid cached image',self.path.read_bytes())

    def test_atomic_write_failure_keeps_old_cache(self):
        result=self.cache.get(ID)
        old=self.path.read_bytes()
        os.utime(self.path,(1,1))
        self.cache._opener.open.return_value=Response(picture())
        with patch('newGeYi.presentation.daily_report_avatars.os.replace',side_effect=OSError('locked')):
            self.assertEqual(result,self.cache.get(ID))
        self.assertEqual(old,self.path.read_bytes())
        self.assertEqual(['10000.png'],[p.name for p in Path(self.tmp.name).iterdir()])

    def test_redirects_are_not_followed(self):
        self.assertIsNone(_NoRedirect().redirect_request(None,None,302,'Found',{},'https://evil.test/a'))
        self.cache._opener.open.side_effect=HTTPError(URL,302,'Found',{'Location':'https://evil.test'},None)
        self.assertEqual('',self.cache.get(ID))
        self.cache._opener.open.side_effect=None
        self.cache._opener.open.return_value=Response(picture(),url='https://evil.test/avatar')
        self.assertEqual('',self.cache.get(ID))

    def test_cached_image_must_be_128_rgb_png(self):
        Image.new('RGB',(20,20)).save(self.path)
        self.cache._opener.open.side_effect=TimeoutError('offline')
        self.assertEqual('',self.cache.get(ID))

if __name__=='__main__':
    unittest.main()
