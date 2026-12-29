Unicode true
!include "MUI2.nsh"
!include "x64.nsh"
!include "LogicLib.nsh"
!include "WinVer.nsh"
!include "FileFunc.nsh"
!include "nsDialogs.nsh"
!define CLS "{6BA59FE8-0DA7-41DB-83DB-B4793AA77612}"
!define HANDLERS "Software\Microsoft\Windows\CurrentVersion\PreviewHandlers"
!define COMKEY "Software\Classes\CLSID\${CLS}"
!define SHELLKEY "ShellEx\{8895b1c6-b41f-4c1c-a562-0d564250836f}"
!define EXTKEY "Software\Classes\.pdf\${SHELLKEY}"
!define PREVKEY "Software\Folio\Preview"
Var Portable
Var InstallChoice
Var PortChoice
Var PreviewBox
Var EnablePreview
Var PathBox
Var BrowseButton
Var ParentPath
Var ProgramPath
Var Updating
RequestExecutionLevel user
ManifestDPIAware true
Name "Filer"
OutFile "FilerSetup.exe"
InstallDir "$LOCALAPPDATA\Programs\Filer"
; One solid block shares repeated content across the Windows libraries.
SetCompressor /SOLID lzma
SetCompressorDictSize 128
CRCCheck force
SetDatablockOptimize on
AllowSkipFiles off
!ifdef FOLIO_SIGNED
 !uninstfinalize 'sign-folio.cmd "%1"' = 0
!endif
BrandingText "Filer"
ShowInstDetails nevershow
ShowUninstDetails nevershow
VIProductVersion "6.2.0.0"
VIAddVersionKey "ProductName" "Filer"
VIAddVersionKey "FileDescription" "Filer Setup"
VIAddVersionKey "FileVersion" "6.2.0.0"
VIAddVersionKey "LegalCopyright" "Folio contributors. AGPL-3.0-or-later"
!define MUI_ICON "Folio\folio.ico"
!define MUI_UNICON "Folio\folio.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEFINISHPAGE_BITMAP "Folio\source\setup-banner.bmp"
!define MUI_WELCOMEPAGE_TITLE "Install or update Filer"
!define MUI_WELCOMEPAGE_TEXT "Save your work and close Filer or Folio, including any PDF previews. Choose a standard update or a separate portable copy on the next screen.$\r$\n$\r$\nStandard setup upgrades Folio in place and keeps your settings. Your default PDF reader stays the same."
!define MUI_WELCOMEPAGE_BUTTON "Next >"
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipForUpdate
!insertmacro MUI_PAGE_WELCOME
Page custom ModePage ModeLeave
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\Filer.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open Filer"
!define MUI_FINISHPAGE_TITLE "Filer is ready"
!define MUI_FINISHPAGE_TEXT "Installed Filer is available from Start. For a portable copy, open Filer.exe in the Filer Portable folder.$\r$\n$\r$\nChoose Menu > Workspace for layouts, language, shortcuts and more."
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipForUpdate
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Folio.Desktop"
!define APPKEY "Software\Classes\Applications\Filer.exe"
!define OLDAPPKEY "Software\Classes\Applications\Folio.exe"
!macro CheckClosed
 check:
 System::Call 'kernel32::OpenMutexW(i 0x100000,i 0,w "Local\Folio.Desktop.Running.v1") p.r0'
 ${If} $0 != 0
   System::Call 'kernel32::CloseHandle(p r0)'
   MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Save your work and close Filer or Folio before continuing." /SD IDCANCEL IDRETRY check
   Abort
 ${EndIf}
!macroend
!macro DisablePreview
 ReadRegStr $0 HKCU "${EXTKEY}" ""
 ${If} $0 == "${CLS}"
    ReadRegStr $1 HKCU "${PREVKEY}" "Previous"
    ${If} $1 == ""
      DeleteRegValue HKCU "${EXTKEY}" ""
      DeleteRegKey /ifempty HKCU "${EXTKEY}"
    ${Else}
      WriteRegStr HKCU "${EXTKEY}" "" "$1"
    ${EndIf}
 ${EndIf}
 DeleteRegKey HKCU "${PREVKEY}"
 DeleteRegValue HKCU "${HANDLERS}" "${CLS}"
 DeleteRegKey HKCU "${COMKEY}"
 DeleteRegKey HKCU "Software\Classes\Folio.Desktop.PDF\${SHELLKEY}"
!macroend
Function RefreshMode
 ${NSD_GetState} $PortChoice $Portable
 ${If} $Portable == 1
  EnableWindow $PreviewBox 0
  EnableWindow $PathBox 1
  EnableWindow $BrowseButton 1
 ${Else}
  EnableWindow $PreviewBox 1
  EnableWindow $PathBox 0
  EnableWindow $BrowseButton 0
 ${EndIf}
FunctionEnd
Function ModeChanged
 Pop $0
 Call RefreshMode
FunctionEnd
Function Browse
 Pop $0
 nsDialogs::SelectFolderDialog "Choose the parent folder for Filer Portable" "$ParentPath"
 Pop $0
 ${If} $0 != error
   StrCpy $ParentPath "$0"
   ${NSD_SetText} $PathBox "$0"
 ${EndIf}
FunctionEnd
Function SkipForUpdate
 ${If} $Updating == 1
   Abort
 ${EndIf}
FunctionEnd
Function ModePage
 Call SkipForUpdate
 !insertmacro MUI_HEADER_TEXT "Choose your workspace" "Filer 6.2.0   /   Windows x64   /   ${FOLIO_SIZE_MB} MB of program files"
 nsDialogs::Create 1018
 Pop $0
 ${If} $0 == error
  Abort
 ${EndIf}
 ${NSD_CreateRadioButton} 0 0 100% 13u "Install or update Filer for this account"
 Pop $InstallChoice
 ${NSD_CreateLabel} 12u 16u 95% 17u "Adds Filer to Start and Installed apps. Keeps existing settings and saved tabs."
 Pop $0
 ${NSD_CreateCheckbox} 12u 35u 94% 14u "Use Filer for PDF previews in Explorer and classic Outlook (64-bit)"
 Pop $PreviewBox
 ${NSD_CreateLabel} 12u 51u 94% 19u "Replaces the PDF preview handler for this account. Run Setup again and clear this option to restore your previous choice."
 Pop $0
 ${NSD_CreateRadioButton} 0 79u 100% 13u "Create a portable copy"
 Pop $PortChoice
 ${NSD_CreateLabel} 12u 95u 95% 20u "Creates a new Filer Portable folder with local settings and the installer. No shortcuts or preview handler are registered."
 Pop $0
 ${NSD_CreateDirRequest} 12u 119u 70% 14u "$ParentPath"
 Pop $PathBox
 ${NSD_CreateBrowseButton} 76% 118u 24% 16u "Browse..."
 Pop $BrowseButton
 ${NSD_OnClick} $BrowseButton Browse
 ${NSD_OnClick} $InstallChoice ModeChanged
 ${NSD_OnClick} $PortChoice ModeChanged
 ${If} $Portable == 1
  ${NSD_Check} $PortChoice
 ${Else}
  ${NSD_Check} $InstallChoice
 ${EndIf}
 ${If} $EnablePreview == 1
  ${NSD_Check} $PreviewBox
 ${EndIf}
 Call RefreshMode
 nsDialogs::Show
FunctionEnd
Function ModeLeave
 ${If} $Updating == 1
   Return
 ${EndIf}
 Call RefreshMode
 ${NSD_GetState} $PreviewBox $EnablePreview
 ${NSD_GetText} $PathBox $ParentPath
 StrCpy $INSTDIR "$ProgramPath"
 ${If} $Portable == 1
  IfFileExists "$ParentPath\." +3
   MessageBox MB_OK|MB_ICONSTOP "Choose an existing folder on a writable drive."
   Abort
  GetFullPathName $INSTDIR "$ParentPath\Filer Portable"
  IfFileExists "$INSTDIR\." 0 +3
   MessageBox MB_OK|MB_ICONSTOP "Filer Portable already exists there. Choose another parent folder."
   Abort
  ClearErrors
  CreateDirectory "$INSTDIR\UserData"
  IfErrors 0 +3
   MessageBox MB_OK|MB_ICONSTOP "Cannot create the folder. Check that the drive is writable."
   Abort
 ${EndIf}
FunctionEnd
Function .onInit
 ${IfNot} ${RunningX64}
    MessageBox MB_OK|MB_ICONSTOP "Filer requires 64-bit Windows."
    Abort
 ${EndIf}
 ${IfNot} ${AtLeastWin10}
    MessageBox MB_OK|MB_ICONSTOP "Filer requires Windows 10 or later."
    Abort
 ${EndIf}
 SetRegView 64
 SetShellVarContext current
 ; Accept only the two known per-user locations. Retain the original path
 ; on updates so existing taskbar pins and external shortcuts still work.
 StrCpy $ProgramPath "$LOCALAPPDATA\Programs\Filer"
 ReadRegStr $0 HKCU "${UNKEY}" "InstallLocation"
 ${If} $0 == "$LOCALAPPDATA\Programs\Folio"
   StrCpy $ProgramPath "$LOCALAPPDATA\Programs\Folio"
 ${EndIf}
 StrCpy $INSTDIR "$ProgramPath"
 StrCpy $ParentPath "$DESKTOP"
 StrCpy $Portable 0
 StrCpy $Updating 0
 ; The app already asked for confirmation. Only reuse options for a
 ; registered installation with a known path. Never infer portable targets.
 ${GetParameters} $3
 ClearErrors
 ${GetOptions} "$3" "/FilerPortable" $4
 ${IfNot} ${Errors}
   StrCpy $Portable 1
 ${EndIf}
 ClearErrors
 ${GetOptions} "$3" "/FilerUpdate" $4
 ${IfNot} ${Errors}
   ReadRegStr $0 HKCU "${UNKEY}" "InstallLocation"
   ${If} $Portable == 0
   ${AndIf} $0 == $ProgramPath
   ${AndIf} ${FileExists} "$ProgramPath\Filer.exe"
     StrCpy $Updating 1
   ${EndIf}
 ${EndIf}
 ${If} $Updating == 1
 ${OrIf} $Portable == 1
   StrCpy $4 80
   wait_for_exit:
   System::Call 'kernel32::OpenMutexW(i 0x100000,i 0,w "Local\Folio.Desktop.Running.v1") p.r0'
   ${If} $0 != 0
     System::Call 'kernel32::CloseHandle(p r0)'
     Sleep 150
     IntOp $4 $4 - 1
     IntCmp $4 0 wait_done wait_done wait_for_exit
   ${EndIf}
   wait_done:
 ${EndIf}
 ClearErrors
 StrCpy $EnablePreview 0
 ReadRegStr $0 HKCU "${EXTKEY}" ""
 ${If} $0 == "${CLS}"
   StrCpy $EnablePreview 1
 ${EndIf}
 !insertmacro CheckClosed
FunctionEnd
Function .onInstSuccess
 ${If} $Updating == 1
   ExecShell "open" "$INSTDIR\Filer.exe"
 ${EndIf}
FunctionEnd
Function un.onInit
 SetRegView 64
 SetShellVarContext current
 ReadRegStr $0 HKCU "${UNKEY}" "InstallLocation"
 ${If} $INSTDIR != "$LOCALAPPDATA\Programs\Filer"
 ${AndIf} $INSTDIR != "$LOCALAPPDATA\Programs\Folio"
  MessageBox MB_OK "Run the installed uninstaller from Windows Settings."
  Abort
 ${EndIf}
 ${If} $0 != $INSTDIR
  MessageBox MB_OK "Run the installed uninstaller from Windows Settings."
  Abort
 ${EndIf}
 !insertmacro CheckClosed
FunctionEnd
Section "Filer" Main
 !insertmacro CheckClosed
 SetOutPath "$INSTDIR"
 ; A staging-only check has no launcher. Make packaging such a tree fail.
 File "Folio\Filer.exe" "Folio\FilerScan.exe" "Folio\FilerPreview.dll"
 File /r /x "Filer.exe" /x "FilerScan.exe" /x "FilerPreview.dll" "Folio\*.*"
 ${If} $Portable == 1
  ClearErrors
  FileOpen $0 "$INSTDIR\portable.flag" w
  FileWrite $0 "Filer Portable 6.2.0"
  FileClose $0
  IfErrors portable_error
  System::Call 'kernel32::CopyFileW(w "$EXEPATH",w "$INSTDIR\InstallFiler.exe",i 1)i.r0'
  StrCmp $0 0 portable_error finished
  portable_error:
  MessageBox MB_OK|MB_ICONSTOP "Portable setup could not finish. Check the available space."
  Abort
 ${EndIf}
 ; Only clean up known program files after the new copy has been written.
 ReadRegStr $0 HKCU "${UNKEY}" "InstallLocation"
 ${If} $0 == $INSTDIR
   ${If} $INSTDIR == "$LOCALAPPDATA\Programs\Folio"
     ; Keep the original target for pinned shortcuts. A byte-for-byte
     ; copy retains the new launcher's icon and Authenticode signature.
     System::Call 'kernel32::CopyFileW(w "$INSTDIR\Filer.exe",w "$INSTDIR\Folio.exe",i 0)i.r0'
     StrCmp $0 0 compatibility_error
     System::Call 'kernel32::CopyFileW(w "$INSTDIR\Filer._pth",w "$INSTDIR\Folio._pth",i 0)i.r0'
     StrCmp $0 0 compatibility_error
     System::Call 'kernel32::CopyFileW(w "$INSTDIR\FilerCLI.cmd",w "$INSTDIR\FolioCLI.cmd",i 0)i.r0'
     StrCmp $0 0 compatibility_error
     Delete "$INSTDIR\FolioScan.exe"
     Delete "$INSTDIR\FolioPreview.dll"
     Delete "$INSTDIR\preview.lib"
     ReadRegStr $0 HKCU "${OLDAPPKEY}\shell\open\command" ""
     ${If} $0 == '"$INSTDIR\Folio.exe" "%1"'
       WriteRegStr HKCU "${OLDAPPKEY}" "FriendlyAppName" "Filer"
       WriteRegStr HKCU "${OLDAPPKEY}\shell\open\command" "" '"$INSTDIR\Filer.exe" "%1"'
       WriteRegStr HKCU "${OLDAPPKEY}" "NoOpenWith" ""
     ${EndIf}
   ${EndIf}
   !include "retired.nsh"
 ${EndIf}
 Delete "$INSTDIR\runtime\Lib\site-packages\spellchecker\resources\ar.json.gz"
 ClearErrors
 WriteUninstaller "$INSTDIR\Uninstall.exe"
 IfErrors compatibility_error
 CreateShortcut "$SMPROGRAMS\Filer.lnk" "$INSTDIR\Filer.exe" "" "$INSTDIR\Filer.exe" 0 SW_SHOWNORMAL "" "Filer PDF reader and editor"
 IfErrors compatibility_error
 ExecWait '"$INSTDIR\Filer.exe" --setup-shortcut "$SMPROGRAMS\Filer.lnk"' $0
 IfErrors compatibility_error
 StrCmp $0 0 +2
 Goto compatibility_error
 ${If} $INSTDIR == "$LOCALAPPDATA\Programs\Folio"
   Delete "$SMPROGRAMS\Folio.lnk"
 ${EndIf}
 WriteRegStr HKCU "${UNKEY}" "DisplayName" "Filer"
 WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "6.2.0"
 WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\Filer.exe,0"
 WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
 WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
 WriteRegStr HKCU "${UNKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
 WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
 WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
 SectionGetSize ${Main} $1
 WriteRegDWORD HKCU "${UNKEY}" "EstimatedSize" $1
 WriteRegStr HKCU "${APPKEY}" "FriendlyAppName" "Filer"
 WriteRegStr HKCU "${APPKEY}\SupportedTypes" ".pdf" ""
 WriteRegStr HKCU "${APPKEY}\shell\open\command" "" '"$INSTDIR\Filer.exe" "%1"'
 WriteRegStr HKCU "Software\Classes\Folio.Desktop.PDF" "" "Filer PDF document"
 WriteRegStr HKCU "Software\Classes\Folio.Desktop.PDF\DefaultIcon" "" "$INSTDIR\Filer.exe,0"
 WriteRegStr HKCU "Software\Classes\Folio.Desktop.PDF\shell\open\command" "" '"$INSTDIR\Filer.exe" "%1"'
 WriteRegStr HKCU "Software\Classes\.pdf\OpenWithProgids" "Folio.Desktop.PDF" ""
 ${If} $EnablePreview == 1
  ReadRegStr $0 HKCU "${EXTKEY}" ""
  ${If} $0 != "${CLS}"
    WriteRegStr HKCU "${PREVKEY}" "Previous" "$0"
  ${EndIf}
  WriteRegStr HKCU "${COMKEY}" "" "Filer PDF Preview"
  WriteRegStr HKCU "${COMKEY}" "DisplayName" "Filer PDF Preview"
  WriteRegStr HKCU "${COMKEY}" "AppID" "{6d2b5079-2f0b-48dd-ab7f-97cec514d30b}"
  WriteRegStr HKCU "${COMKEY}\InprocServer32" "" "$INSTDIR\FilerPreview.dll"
  WriteRegStr HKCU "${COMKEY}\InprocServer32" "ThreadingModel" "Apartment"
  WriteRegStr HKCU "${HANDLERS}" "${CLS}" "Filer PDF Preview"
  WriteRegStr HKCU "Software\Classes\Folio.Desktop.PDF\${SHELLKEY}" "" "${CLS}"
  WriteRegStr HKCU "${EXTKEY}" "" "${CLS}"
 ${Else}
  !insertmacro DisablePreview
 ${EndIf}
 System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
 Goto finished
 compatibility_error:
 MessageBox MB_OK|MB_ICONSTOP "Could not update the program files or Start menu shortcut. Close Filer, Folio and any PDF previews, then run Setup again."
 Abort
 finished:
 ${If} $Updating == 1
   SetAutoClose true
 ${EndIf}
SectionEnd
Section "Uninstall"
 !insertmacro DisablePreview
 Delete "$SMPROGRAMS\Filer.lnk"
 ${If} $INSTDIR == "$LOCALAPPDATA\Programs\Folio"
   ReadRegStr $0 HKCU "${OLDAPPKEY}\shell\open\command" ""
   ${If} $0 == '"$INSTDIR\Filer.exe" "%1"'
     DeleteRegKey HKCU "${OLDAPPKEY}"
   ${EndIf}
   Delete "$INSTDIR\Folio.exe"
   Delete "$INSTDIR\Folio._pth"
   Delete "$INSTDIR\FolioCLI.cmd"
   Delete "$INSTDIR\FolioScan.exe"
   Delete "$INSTDIR\FolioPreview.dll"
   Delete "$INSTDIR\preview.lib"
 ${EndIf}
 DeleteRegKey HKCU "${UNKEY}"
 DeleteRegKey HKCU "${APPKEY}"
 DeleteRegValue HKCU "Software\Classes\.pdf\OpenWithProgids" "Folio.Desktop.PDF"
 DeleteRegKey HKCU "Software\Classes\Folio.Desktop.PDF"
 DeleteRegKey HKCU "Software\Folio\FolioDesktop"
 DeleteRegKey /ifempty HKCU "Software\Folio"
 !include "remove.nsh"
 Delete "$INSTDIR\Uninstall.exe"
 RMDir "$INSTDIR"
 RMDir "$LOCALAPPDATA\Folio\Instance"
 RMDir "$LOCALAPPDATA\Folio"
 System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd
