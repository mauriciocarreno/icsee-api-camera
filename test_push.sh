#!/bin/bash
fuser -k 3012/tcp 1986/tcp 8556/tcp || true
node server.js > debug_shell.log 2>&1 &
PID=$!
sleep 15
echo "--- PROBANDO HEALTH ---" >> debug_shell.log
curl -v http://localhost:3012/health >> debug_shell.log 2>&1
echo "--- PROBANDO PUSH ---" >> debug_shell.log
curl -v -X POST -F "audio=@test.mp3" http://localhost:3012/play-audio >> debug_shell.log 2>&1
sleep 15
kill $PID
cat debug_shell.log
