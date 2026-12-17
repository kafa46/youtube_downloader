# CJU-Tube

<img src="server/static/imgs/favicon/cju-tube.png" width="200px">


## Development Background

- `CJU-Tube` is an open source for youtube downloading developed by Cheongju university.
- `CJU-Tube is aim to:
  - No commercial advertisements
  - No automatic page transfer
  - No gather user information (Cookie)
  - Web-based service
- `Note`: we check packet information for security & traffic analysis.

## Tech stack

- Principal: `Python` first!
- Front-end: HTML5, CSS3, JavaScript, Bootstrap
- Back-end: flask, yt-dlp, shell scripting
- Network: nginx, uwsgi

## YouTube extraction setup

- Python 3.11 or later is required: recent yt-dlp and yt-dlp-ejs releases do not
  support Python 3.10. Production uses `venv313` (Python 3.13).
  Create it with `python3.13 -m venv venv313` and install the dependencies with
  `venv313/bin/python -m pip install -r requirements.txt`.
  The `yt-dlp[default]` dependency includes the matching EJS challenge solver.
- Install the Deno runtime (tested with 2.9.9) as `venv313/bin/deno`, alongside the
  Python executable. Both the Python API and subprocess calls use this path.
  See the [official EJS setup guide](https://github.com/yt-dlp/yt-dlp/wiki/EJS).
- `scripts/update_ytdlp.sh` runs from cron every day at 02:30. It upgrades yt-dlp,
  checks it with test videos, rolls back on failure, and reloads the Gunicorn
  workers (HUP). The log is `/var/log/tube-downloader/ytdlp-update.log`.
- Video links containing `list=` are processed as a single video. API calls use
  `noplaylist=True`; CLI calls use `--no-playlist`.
- Reload the Gunicorn workers after changing the code or dependencies.

## History

|Date|Topic|Description|
|:--|:--|:--|
|2023.03.25|Add traffic analysis|Count & check incomming request for system analysis & debugging|
|2023.03.22|Bug fix|Fix download file name by removing special characters|
|2023.03.15|Initial Release|Launch system with minimal functionality|

## References

- Here is the table contianing all material we referenced.

|Type|Description|Link|
|:--|:--|:--|
|Blog|PYTHON FLASK - 접속자 IP 체크하기 - Air's blog - 티스토리|[link](https://blogair.tistory.com/63)|
|Github|`user-agents`: identify/detect devices like mobile phones, tablets and their capabilities by parsing (browser/HTTP) user agent strings|[link](https://github.com/selwin/python-user-agents)|
|Github|`ua-parser`: A python implementation of the UA Parser|[link](https://github.com/ua-parser/uap-python)|
|Blog|`ipinfo.io`: The trusted source for IP address data|[link](https://ipinfo.io/)|
|Blog|Python Flask에서 현재 주소 Url 알아내는 방법|[link](https://webisfree.com/2017-09-24/python-flask%EC%97%90%EC%84%9C-%ED%98%84%EC%9E%AC-%EC%A3%BC%EC%86%8C-url-%EC%95%8C%EC%95%84%EB%82%B4%EB%8A%94-%EB%B0%A9%EB%B2%95)|
|Blog|브라우저의 사용자 에이전트는 왜 이렇게 복잡하게 생겼을까?|[link](https://wormwlrm.github.io/2021/10/11/Why-User-Agent-string-is-so-complex.html)|
|Q&A|How do I get the user agent with Flask?|[link](https://stackoverflow.com/questions/9878020/how-do-i-get-the-user-agent-with-flask)|
