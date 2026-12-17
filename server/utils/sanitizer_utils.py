from typing import Dict
from html_sanitizer import Sanitizer
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

def sanitizer(html_string: str = None) -> str:
    '''HTML sanitizer'''
    sani = Sanitizer()
    # 정수 혹은 실수 데이터일 경우 그대로 리턴
    if isinstance(html_string, int) or isinstance(html_string, float) :
        return html_string
    # 문자열일 경우 sanitize 수행
    if html_string:
        html_string = sani.sanitize(html_string)
        return html_string
    # 값이 없을 경우 그대로 리턴
    return html_string


def sanitize_json_or_dict(request_json: Dict[str, str] = None) -> Dict[str, any]:
    '''Sanitize request.json or Dict -> return sanitized Dict'''
    sanitized_dic = {
        k: sanitizer(v) for k, v in request_json.items()
    }
    return sanitized_dic


def normalize_yt_single_video(raw_url: str) -> str:
    """
    Normalize various YouTube URL forms into a canonical single-video watch URL.
    - Handles youtu.be short links, shorts/embed URLs, and strips playlist params.
    - Ensures https scheme and www.youtube.com host.
    """
    if not raw_url:
        return ''

    url = raw_url.strip()
    if not url:
        return ''

    parsed = urlparse(url if '://' in url else f'https://{url}')
    host = parsed.netloc.lower()
    if host.startswith('m.'):
        host = host[2:]

    path = parsed.path or ''
    query = parse_qs(parsed.query, keep_blank_values=False)

    video_id = ''
    time_param = query.get('t') or query.get('start')
    timestamp = time_param[0] if time_param else None

    if host == 'youtu.be':
        video_id = path.lstrip('/')
    elif host.endswith('youtube.com'):
        if path.startswith('/watch'):
            video_id = (query.get('v') or [''])[0]
        elif path.startswith('/shorts/'):
            video_id = path.split('/', 2)[2] if len(path.split('/', 2)) > 2 else ''
        elif path.startswith('/embed/'):
            video_id = path.split('/', 2)[2] if len(path.split('/', 2)) > 2 else ''

    if not video_id:
        # Could not detect a single video ID; return the sanitized original URL.
        return parsed.geturl()

    new_query = {'v': video_id}
    if timestamp:
        new_query['t'] = timestamp

    normalized = urlunparse((
        'https',
        'www.youtube.com',
        '/watch',
        '',
        urlencode(new_query),
        '',
    ))
    return normalized
