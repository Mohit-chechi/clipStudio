# Downloads the face finder used to keep the speaker in the middle of the frame.
# Run from the project folder:  powershell -ExecutionPolicy Bypass -File scripts\get-face-model.ps1
$ErrorActionPreference = "Stop"
$target = Join-Path $PSScriptRoot "..\backend\assets\face_detection_yunet_2023mar.onnx"
$url = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"

if ((Test-Path $target) -and (Get-Item $target).Length -gt 100000) {
    Write-Host "Face model is already there."
    exit 0
}
Invoke-WebRequest -Uri $url -OutFile $target
if ((Get-Item $target).Length -lt 100000) {
    Remove-Item $target
    throw "Download gave a tiny file, not the model. Download it in your browser and save it to backend\assets."
}
Write-Host "Face model downloaded."
