# Rebuilds MiladyPet.exe using the C# compiler that ships with Windows.
$here = $PSScriptRoot
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$res = 'open','half','closed','happy' | ForEach-Object { "/resource:$here\sprites\$_.png,$_.png" }
& "$fw\csc.exe" /nologo /target:winexe /optimize+ "/out:$here\MiladyPet.exe" "/lib:$fw\WPF" /r:PresentationCore.dll /r:PresentationFramework.dll /r:WindowsBase.dll /r:System.Xaml.dll $res "$here\MiladyPet.cs"
exit $LASTEXITCODE
