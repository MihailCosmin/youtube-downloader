; Releases up to 0.2.0 were installed as "ytd". Remove that install first, or both would stay.
; The silent uninstaller keeps the settings, queue and history: they are filed under the
; identifier ro.micomu.ytd, which did not change.
Var YtdRemoved
Var YtdHadDesktopIcon

!macro NSIS_HOOK_PREINSTALL
  ReadRegStr $R0 HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ytd" "InstallLocation"
  StrCmp $R0 "" ytd_done
  ; the value is quoted
  StrCpy $R1 $R0 1
  StrCmp $R1 '"' 0 +2
    StrCpy $R0 $R0 -1 1
  IfFileExists "$R0\uninstall.exe" 0 ytd_done
  DetailPrint "Removing the earlier install (ytd)"
  StrCpy $YtdRemoved 1
  IfFileExists "$DESKTOP\ytd.lnk" 0 +2
    StrCpy $YtdHadDesktopIcon 1
  ; _?= makes ExecWait wait for the uninstaller, which then cannot delete itself
  ExecWait '"$R0\uninstall.exe" /S _?=$R0'
  Delete "$R0\uninstall.exe"
  RMDir "$R0"
  ytd_done:
!macroend

; An update run by the app itself (/UPDATE) creates no shortcuts, as they are expected to exist:
; the ones of "ytd" are gone with it, so make the new ones here.
!macro NSIS_HOOK_POSTINSTALL
  StrCmp $YtdRemoved 1 0 ytd_shortcuts_done
  StrCmp $UpdateMode 1 0 ytd_shortcuts_done
  CreateShortcut "$SMPROGRAMS\${PRODUCTNAME}.lnk" "$INSTDIR\${MAINBINARYNAME}.exe"
  !insertmacro SetLnkAppUserModelId "$SMPROGRAMS\${PRODUCTNAME}.lnk"
  StrCmp $YtdHadDesktopIcon 1 0 ytd_shortcuts_done
  CreateShortcut "$DESKTOP\${PRODUCTNAME}.lnk" "$INSTDIR\${MAINBINARYNAME}.exe"
  !insertmacro SetLnkAppUserModelId "$DESKTOP\${PRODUCTNAME}.lnk"
  ytd_shortcuts_done:
!macroend
