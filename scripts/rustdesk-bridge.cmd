@echo off
rem Local RustDesk tunnel: 127.0.0.1:21118 -> WorkBuddy share gateway /rustdesk-ws -> cloud direct server.
cd /d "%~dp0\.."
python "services\rustdesk\rd_ws_bridge.py" client --env-file ".state\rustdesk\local.env" %*
