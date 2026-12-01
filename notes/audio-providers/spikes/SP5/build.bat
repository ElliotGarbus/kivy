@echo off
rem Build sp5_engine.dll next to this file with MSVC 2022 (x64).
setlocal
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d "%~dp0"
cl /nologo /O2 /EHsc /std:c++17 /LD sp5_engine.cpp /Fe:sp5_engine.dll ^
   mfplat.lib mf.lib mfuuid.lib mfreadwrite.lib ole32.lib oleaut32.lib
