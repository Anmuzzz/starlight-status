param($jdk="$PSScriptRoot\..\..\work\jdk17.0.21_1",$bt="$PSScriptRoot\..\..\work\android-15",$platform="$PSScriptRoot\..\..\work\android-35")
$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
$env:JAVA_HOME=(Resolve-Path $jdk).Path
$env:Path="$env:JAVA_HOME\bin;$env:Path"
$android="$platform\android.jar"
function CheckExit {if($LASTEXITCODE){throw "Exit $LASTEXITCODE"}}
New-Item -ItemType Directory -Force build,build\classes | Out-Null
& "$bt\aapt2.exe" compile --dir res -o build\res.zip
CheckExit
& "$bt\aapt2.exe" link -I $android --manifest AndroidManifest.xml --java build -o build\app.apk build\res.zip
CheckExit
javac -encoding UTF-8 --release 8 -cp "$android;jsch.jar" -d build\classes build\dev\pulse\R.java src\dev\pulse\Main.java src\dev\pulse\Monitor.java
CheckExit
jar cf build\app.jar -C build\classes .
java -cp "$bt\lib\d8.jar" com.android.tools.r8.D8 --min-api 28 --lib $android --output build build\app.jar jsch.jar
CheckExit
jar uf build\app.apk -C build classes.dex
CheckExit
& "$bt\zipalign.exe" -f 4 build\app.apk build\aligned.apk
CheckExit
if(!(Test-Path build\debug.jks)){keytool -genkeypair -keystore build\debug.jks -alias pulse -storepass android -keypass android -keyalg RSA -validity 10000 -dname CN=Pulse}
java -jar "$bt\lib\apksigner.jar" sign --ks build\debug.jks --ks-pass pass:android --out ..\Pulse.apk build\aligned.apk
CheckExit
java -jar "$bt\lib\apksigner.jar" verify --verbose ..\Pulse.apk
CheckExit
