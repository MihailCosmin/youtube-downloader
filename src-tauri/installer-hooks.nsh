; Releases up to 0.2.0 were installed as "ytd". Remove that install first, or both would stay.
; The silent uninstaller keeps the settings, queue and history: they are filed under the
; identifier ro.micomu.ytd, which did not change.
!macro NSIS_HOOK_PREINSTALL
  ReadRegStr $R0 HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ytd" "InstallLocation"
  StrCmp $R0 "" ytd_done
  ; the value is quoted
  StrCpy $R1 $R0 1
  StrCmp $R1 '"' 0 +2
    StrCpy $R0 $R0 -1 1
  IfFileExists "$R0\uninstall.exe" 0 ytd_done
  DetailPrint "Removing the earlier install (ytd)"
  ; _?= makes ExecWait wait for the uninstaller, which then cannot delete itself
  ExecWait '"$R0\uninstall.exe" /S _?=$R0'
  Delete "$R0\uninstall.exe"
  RMDir "$R0"
  ytd_done:
!macroend
