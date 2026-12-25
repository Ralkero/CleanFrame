rem Results and temporary files of their own. AI models are only read, from the test copy if there is one.
set "CLEANFRAME_RESULTS=%ROOT%\build\p14\try\results"
set "CLEANFRAME_TEMP=%ROOT%\build\p14\try\temp"
if exist "%ROOT%\local\home\models" set "CLEANFRAME_HOME=%ROOT%\local\home"
if not exist "%CLEANFRAME_RESULTS%" mkdir "%CLEANFRAME_RESULTS%"
if not exist "%CLEANFRAME_TEMP%" mkdir "%CLEANFRAME_TEMP%"
