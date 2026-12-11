@echo off
rem Compile the addons for GRASS from a conda package (see
rem conda_addons_compile.py). The compiler of the conda environment is set
rem up by batch files, so this runs in cmd.
rem
rem Usage: conda_addons_compile.bat ENVIRONMENT GRASS_SOURCE ADDONS_SOURCE DESTINATION

rem Only Windows and, after the activation, the conda environment and the
rem compiler are on PATH. The CI runner has other copies of libraries GRASS
rem depends on, and Python would load the one it finds first.
set "PATH=C:\Windows\System32;C:\Windows;C:\Windows\System32\Wbem;C:\Windows\System32\WindowsPowerShell\v1.0"
call "%CONDA%\condabin\conda.bat" activate %1
if errorlevel 1 exit /b 1

rem GRASS keeps headers for functions missing in MSVC (unistd.h, strings.h)
rem in its source tree and does not install them. cl adds the options in
rem the CL variable to every compilation.
set "CL=/I%~f2\msvc"

call grass --tmp-project XY --exec python "%~dp0conda_addons_compile.py" "%~f3" "%~f4"
exit /b %errorlevel%
