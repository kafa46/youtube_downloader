# server/views/tube_download_views.py

from asyncio import sleep
import glob
import os
import shutil
from subprocess import Popen, PIPE, STDOUT
import re
import tempfile
import time
from pathlib import Path
from flask import Blueprint, jsonify, render_template, redirect, send_file, url_for, request
from flask_socketio import emit

from config import DOWNLOAD_PATH, FILE_TYPE, REG_REPLACE
from server import socketio
from server.utils.download_utils import save_client_packet_info, save_download_status
from server.utils.sanitizer_utils import sanitize_json_or_dict, sanitizer
from tube_downloader.yt_dl import (
    get_all_format, get_audio_format_only, ytdlp_options, YTDLP_COMMAND, YTDLP_ARGS,
)
from yt_dlp import YoutubeDL

bp = Blueprint('download', __name__, url_prefix='/download')

@bp.route('/check_downloadable', methods=['POST'])
def check_downloadable():
    params = request.json
    url = sanitizer(params['url'])
    try:
        ydl = YoutubeDL(ytdlp_options())
        info_dic = ydl.extract_info(url, download=False)
        downloadables = get_all_format(url)
    except Exception as e:
        print(f'\nerror: {e}')
        return jsonify({'code': '400', 'error': str(e)})

    if not downloadables:
        print(f"[download] no formats from yt-dlp url={url}")
    data = {
        'code': '200' if downloadables else '400',
        'files': downloadables,
        'title': info_dic.get('title'),
        'thumbnail_url': info_dic.get('thumbnail'),
        'duration': info_dic.get('duration_string'),
        'video_id': info_dic.get('id'),
        'filesize_approx': info_dic.get('filesize_approx'),
        'is_live': info_dic.get('live_status')
    }

    save_ok = save_client_packet_info(request)
    data['db_stored'] = 'True' if save_ok else 'False'

    return jsonify(data)

@bp.route('/downloading', methods=['POST'])
def downloading():
    def log(msg):
        print(f'[download] {msg}')

    # yt-dlp 공통 옵션
    COMMON_ARGS = [
        *YTDLP_ARGS,
        '--retries', '5',
        '--fragment-retries', '5',
        '--merge-output-format', 'mp4',
        '--user-agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    ]

    # 0) 파라미터 파싱
    params_original = request.get_json(force=True) or {}
    params = sanitize_json_or_dict(params_original)
    socket_id = params_original.get("socket_id")
    os.makedirs(DOWNLOAD_PATH, exist_ok=True)
    start_ts = time.time()
    before_files = {
        p.name: p.stat().st_mtime for p in Path(DOWNLOAD_PATH).glob('*') if p.is_file()
    }

    url = params.get('url', '').strip()
    if not url:
        return jsonify({'code': '400', 'error': 'url missing'}), 400

    # ✅ 포맷 ID는 무조건 문자열로 (하이픈 포함 가능)
    video_idx = str(params.get('video_idx', '')).strip()
    file_type = FILE_TYPE.get(str(params.get('type')))
    try:
        file_size_approx_from_js = int(params.get('file_size', 0))
    except Exception:
        file_size_approx_from_js = 0

    if not file_type:
        return jsonify({'code': '400', 'error': 'invalid type'}), 400

    # 1) 메타 및 파일명
    info_dic = YoutubeDL(ytdlp_options()).extract_info(url, download=False)
    video_title = (info_dic.get('title') or 'video').strip()
    resolution = info_dic.get('resolution') or 'audio'

    for old, new in REG_REPLACE:
        video_title = video_title.replace(old, new)

    # 2) 오디오 포맷 추출 (문자열 ID)
    m4a_audio = get_audio_format_only(url) or {}
    audio_idx = str(m4a_audio.get('id', '')).strip()
    log(f'start url={url} title=\"{video_title}\" type={file_type} video_idx={video_idx} audio_idx={audio_idx}')

    # (선택) 간단한 화이트리스트 검증
    import re
    FORMAT_ID_RE = re.compile(r'^[0-9A-Za-z_.:-]*$')
    if video_idx and not FORMAT_ID_RE.fullmatch(video_idx):
        return jsonify({'code': '400', 'error': 'invalid video format id'}), 400
    if audio_idx and not FORMAT_ID_RE.fullmatch(audio_idx):
        return jsonify({'code': '400', 'error': 'invalid audio format id'}), 400

    # 3) -f 인자와 출력 템플릿(절대경로) 구성
    if file_type == 'mp4':
        if not video_idx:
            return jsonify({'code': '400', 'error': 'video format id missing'}), 400
        if not audio_idx:
            return jsonify({'code': '400', 'error': 'audio format not found'}), 400
        fmt = f'{video_idx}+{audio_idx}'
        file_name = f'{video_title}_({resolution}).mp4'
        out_tmpl = os.path.join(DOWNLOAD_PATH, f'{video_title}_({resolution}).%(ext)s')
        popen_cmd = [*YTDLP_COMMAND, *COMMON_ARGS, '-f', fmt, '-o', out_tmpl, url]

    elif file_type == 'm4a':
        fmt = audio_idx or video_idx
        if not fmt:
            return jsonify({'code': '400', 'error': 'audio format id missing'}), 400
        file_name = f'{video_title}.m4a'
        out_tmpl = os.path.join(DOWNLOAD_PATH, f'{video_title}.%(ext)s')
        popen_cmd = [*YTDLP_COMMAND, *COMMON_ARGS, '-f', fmt, '-o', out_tmpl, url]

    elif file_type == 'mp3':
        fmt = audio_idx or video_idx
        if not fmt:
            return jsonify({'code': '400', 'error': 'audio format id missing'}), 400
        file_name = f'{video_title}.mp3'
        out_tmpl = os.path.join(DOWNLOAD_PATH, f'{video_title}.%(ext)s')
        popen_cmd = [*YTDLP_COMMAND, *COMMON_ARGS, '-x', '--audio-format', 'mp3', '-o', out_tmpl, url]

    else:
        fmt = video_idx or audio_idx
        if not fmt:
            return jsonify({'code': '400', 'error': 'no valid format id'}), 400
        file_name = f'{video_title}.mp4'
        out_tmpl = os.path.join(DOWNLOAD_PATH, f'{video_title}.%(ext)s')
        popen_cmd = [*YTDLP_COMMAND, *COMMON_ARGS, '-f', fmt, '-o', out_tmpl, url]
    log(f'command: {" ".join(popen_cmd)} out_tmpl={out_tmpl}')

    # ✅ 정수/소수 모두 매칭
    progress_pattern = re.compile(r"\[download\]\s+(\d{1,3}(?:\.\d+)?)%")

    progress_info = {
        'download_type': file_type,
        'current_ext': None,
        'progress': 0,
        'status': 'preparing',
        'file_name': file_name
    }
    if socket_id:
        socketio.emit('progress', progress_info, to=socket_id)

    def run_cmd(cmd, full_log, progress_info):
        dest_file_local = None
        merged_file_local = None
        try:
            result_local = 1
            with Popen(cmd, stdout=PIPE, stderr=STDOUT, text=True, bufsize=1) as process:
                for line in process.stdout:
                    full_log.append(line)
                    line_stripped = line.strip()

                    m_dest = re.search(r'\[download\]\s+Destination:\s+(.+)$', line_stripped)
                    if m_dest:
                        dest_file_local = m_dest.group(1).strip()
                        log(f'destination detected: {dest_file_local}')

                    m_merge = re.search(r'Merging formats into\s+"(.+)"', line_stripped)
                    if m_merge:
                        merged_file_local = m_merge.group(1).strip()
                        log(f'merged file detected: {merged_file_local}')

                    m_ext = re.search(r'Destination:\s+.+(\.\w+)$', line_stripped)
                    if m_ext:
                        progress_info['current_ext'] = m_ext.group(1)

                    m = progress_pattern.search(line_stripped)
                    if m:
                        progress_info['progress'] = m.group(1)
                        progress_info['status'] = 'downloading'
                        if socket_id:
                            socketio.emit('progress', progress_info, to=socket_id)

                result_local = process.wait()
        except Exception as e:
            progress_info['status'] = 'error'
            if socket_id:
                socketio.emit('complete', progress_info, to=socket_id)
            return 1, dest_file_local, merged_file_local, full_log

        return result_local, dest_file_local, merged_file_local, full_log

    # 4) 실행 + 진행률 파싱
    full_log = []
    result, dest_file, merged_file, full_log = run_cmd(popen_cmd, full_log, progress_info)

    # 실패 시 안전 포맷으로 폴백
    if result != 0:
        fallback_fmt = 'bv*[ext=mp4][height<=1080]+ba[ext=m4a]/bv*+ba/b'
        retry_cmd = [*YTDLP_COMMAND, *COMMON_ARGS, '-f', fallback_fmt, '-o', out_tmpl, url]
        log(f'retry with fallback format: {fallback_fmt}')
        result, dest_file, merged_file, full_log = run_cmd(retry_cmd, full_log, progress_info)

    # 4-1) 실제 생성된 파일 결정 (병합 결과 우선)
    final_path = None
    if merged_file and Path(merged_file).exists():
        final_path = merged_file
    elif dest_file and Path(dest_file).exists():
        final_path = dest_file
    else:
        base = os.path.join(DOWNLOAD_PATH, f'{video_title}_({resolution})')
        candidates = []
        for ext in ('.mp4', '.mkv', '.webm', '.m4a', '.mp3'):
            candidates.extend(glob.glob(base + ext))
        if candidates:
            final_path = max(candidates, key=lambda p: Path(p).stat().st_mtime)

    if final_path is None:
        fallback = os.path.join(DOWNLOAD_PATH, file_name)
        if Path(fallback).exists():
            final_path = fallback
    if final_path is None:
        # 다운로드 폴더 내 새로 생긴(또는 수정된) 최신 파일을 최후의 수단으로 사용
        candidates = []
        for p in Path(DOWNLOAD_PATH).glob('*'):
            if not p.is_file():
                continue
            if p.name in before_files and p.stat().st_mtime <= before_files[p.name]:
                continue
            if p.stat().st_mtime < start_ts - 2:  # 실행 이전 파일은 제외
                continue
            candidates.append(p)
        if candidates:
            latest = max(candidates, key=lambda p: p.stat().st_mtime)
            final_path = latest.as_posix()
    log(f'final_path resolved: {final_path}')

    if final_path:
        file_name = os.path.basename(final_path)
        progress_info['file_name'] = file_name

    progress_info['status'] = 'completed' if result == 0 and final_path else 'error'
    if socket_id:
        socketio.emit('complete', progress_info, to=socket_id)

    if progress_info['status'] == 'error':
        err_tail = ''.join(full_log[-50:])
        log(f'error status result={result} detail_tail={err_tail}')
        return jsonify({
            'code': '400',
            'error': 'download/merge failed or file not found',
            'detail': err_tail
        })

    # 5) 결과 저장
    file_path = final_path or os.path.join(DOWNLOAD_PATH, file_name)
    try:
        file_size_real = int(os.path.getsize(file_path) / (1000 * 1000))
    except Exception as e:
        print(f'filesize read error: {e}')
        file_size_real = -1
    log(f'success file_path={file_path} size_mb={file_size_real}')

    save_download_status({
        'referrer': sanitizer(request.remote_addr),
        'yt_url': sanitizer(url),
        'yt_title': sanitizer(video_title),
        'yt_type': file_type,
        'yt_size_mb': file_size_real,
        'yt_resolution': resolution,
    })

    return jsonify({'code': '200', 'file_path': file_path, 'file_name': file_name})

@bp.route('/request_file', methods=['GET'])
def request_file():
    file_path = request.args.get('file')
    file_name = file_path.split('/')[-1]
    final_path = os.path.join(DOWNLOAD_PATH, file_name)

    if not os.path.exists(final_path):
        print(f'[download] request_file missing: {final_path}')
        return jsonify({'code': '404', 'error': 'file not found'}), 404

    cache = tempfile.NamedTemporaryFile()
    with open(final_path, 'rb') as fp:
        shutil.copyfileobj(fp, cache)
        cache.flush()
    cache.seek(0)
    os.remove(final_path)

    return send_file(cache, as_attachment=True, download_name=file_name)

@socketio.on('connect')
def handle_connect():
    print('Client connected:', request.sid)
