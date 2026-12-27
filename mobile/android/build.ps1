param([Parameter(Mandatory=$true)][string]$Tools,[Parameter(Mandatory=$true)][string]$Platform)
$ErrorActionPreference='Stop'
$toolsPath=(Resolve-Path -LiteralPath $Tools).Path
$jar=(Resolve-Path -LiteralPath (Join-Path $Platform 'android.jar')).Path
Set-Location -LiteralPath $PSScriptRoot
$fullJar=$jar; $jar=Resolve-Path -Relative $jar
$dir=('out-'+[guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path "$dir\classes","$dir\dex" | Out-Null
function Invoke-AndroidStep([string]$Exe,[string[]]$Arguments) {
    & $Exe @Arguments
    if($LASTEXITCODE -ne 0){throw "$Exe derleme adımı başarısız."}
}
Invoke-AndroidStep "$toolsPath\aapt2.exe" @('compile','--dir','res','-o',"$dir\res.zip")
Invoke-AndroidStep "$toolsPath\aapt2.exe" @('link','-o',"$dir\base.apk",'-I',$jar,'--manifest','AndroidManifest.xml',"$dir\res.zip")
Invoke-AndroidStep 'javac' @('-encoding','UTF-8','-source','8','-target','8','-bootclasspath',"$jar;$toolsPath\core-lambda-stubs.jar",'-d',"$dir\classes",'Address.java','Home.java')
Invoke-AndroidStep 'jar' @('cf',"$dir\app.jar",'-C',"$dir\classes",'.')
Invoke-AndroidStep 'java' @('-cp',"$toolsPath\lib\d8.jar",'com.android.tools.r8.D8','--lib',$jar,'--min-api','26','--output',"$dir\dex","$dir\app.jar")
Invoke-AndroidStep 'jar' @('uf',"$dir\base.apk",'-C',"$dir\dex",'classes.dex')
Invoke-AndroidStep "$toolsPath\zipalign.exe" @('-f','4',"$dir\base.apk","$dir\aligned.apk")
$env:JARVIS_TEST_KEYPASS=[guid]::NewGuid().ToString("N")
try {
    Invoke-AndroidStep 'keytool' @('-genkeypair','-keystore',"$dir\test.p12",'-alias','localtest','-storepass:env','JARVIS_TEST_KEYPASS','-keypass:env','JARVIS_TEST_KEYPASS','-storetype','PKCS12','-keyalg','RSA','-keysize','3072','-validity','3650','-dname','CN=Jarvis Local Test')
    Invoke-AndroidStep 'java' @('-jar',"$toolsPath\lib\apksigner.jar",'sign','--ks',"$dir\test.p12",'--ks-pass','env:JARVIS_TEST_KEYPASS','--out',"$dir\Jarvis-Test.apk","$dir\aligned.apk")
} finally {
    Remove-Item Env:\JARVIS_TEST_KEYPASS
    if(Test-Path -LiteralPath "$dir\test.p12"){Remove-Item -LiteralPath "$dir\test.p12"}
}
Invoke-AndroidStep 'java' @('-jar',"$toolsPath\lib\apksigner.jar",'verify','--verbose',"$dir\Jarvis-Test.apk")
Invoke-AndroidStep "$toolsPath\zipalign.exe" @('-c','4',"$dir\Jarvis-Test.apk")
Write-Output (Resolve-Path "$dir\Jarvis-Test.apk").Path

