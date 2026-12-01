$ErrorActionPreference = "Stop"
Write-Host "服务器网站：http://127.0.0.1:18173 （保持本窗口开启）"
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -L 127.0.0.1:18173:127.0.0.1:18173 lab3-liudawei
