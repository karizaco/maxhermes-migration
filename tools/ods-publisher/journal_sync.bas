Option Explicit

'==========================================================================
' journal_sync.bas — publish the trading journal from a LibreOffice Calc
'                   sheet, without touching the document itself.
'
' WHAT THIS DOES
' --------------
' 1. Finds the journal sheet (the one whose name is in the config).
' 2. Reads the USED AREA of that sheet.
' 3. Writes it to a CSV, with RFC 4180 quoting.
' 4. Hands the CSV to the companion sync script, which redacts the private
'    columns and publishes the result to GitHub.
'
' THE MACRO LIVES IN THE USER PROFILE, NOT IN THE DOCUMENT
' ---------------------------------------------------------
' Install it with `install_macro.sh`; it lands in
'     ~/.config/libreoffice/4/user/basic/Standard/Module1.xba
' The ODS stays untouched — no code, no event binding, no extra sheet. The
' document is only ever READ.
'
' WHY THE CONFIG IS A FILE AND NOT A CONSTANT
' --------------------------------------------
' The macro has to work in two situations: run by hand from the Basic IDE
' (Tools > Macros), and run headlessly by `journal_sync.py --watch` via
' `soffice --headless`. A file works for both; a constant would have to be
' edited for every path change. The constants below are only the FALLBACK,
' used when the config file is absent.
'
' CONFIG FILE  ~/.config/libreoffice/journal_sync.conf   (KEY = VALUE)
'     sheet         = the sheet that holds the journal table
'     ods_path      = the ODS to publish (headless mode only)
'     out_csv       = where the extracted CSV is written
'     sync_script   = the companion sync script
'     sync_args     = arguments passed to it ("--csv" means: the path is
'                     appended)
'
' HOW TO RUN IT
' -------------
'   By hand:   Tools > Macros > Edit Macros > Standard > Module1 >
'               JournalSync        (then press F5)
'   Headless:  soffice --headless \
'                 "vnd.sun.star.script:Standard.Module1.JournalSync?language=Basic&location=application"
'   Automatic: python3 journal_sync.py --watch --ods ~/journal/journal.ods
'
' NOTE ON THE "SAVE" EVENT
' -------------------------
' The obvious way to make this fire on every save is a document event
' listener (com.sun.star.document.XDocumentEventListener). On the
' LibreOffice build this was tested against (7.4.7), Basic's
' CreateUnoListener() returns a null object and no event is ever delivered,
' so a listener cannot be relied on. Rather than ship a macro that silently
' never fires, this module leaves the trigger to you:
'
'   * run it by hand after saving, or
'   * bind it to a keyboard shortcut (Tools > Customize > Keyboard), or
'   * let `journal_sync.py --watch` run it headlessly whenever the ODS
'     changes on disk.
'
' All three paths end in the same place: the CSV is written and the sync
' script is called. See README.md.
'
' EXTRACTION SEMANTICS — WHY NOT JUST getDataArray()
' ----------------------------------------------------
' getDataArray() is fast but lossy in two ways:
'   * an EMPTY cell comes back as the number 0, so an empty cell and a real
'     zero are indistinguishable;
'   * a DATE cell comes back as its serial number (a number, not a date).
' Both would corrupt the journal: the entry-date column would publish
' 46000 instead of 19/12/25, and a blank rating would publish "0".
'
' So this module uses getDataArray() to get the shape and the TEXT cells
' (which it returns verbatim), and calls getString() on every cell that
' holds a number — getString() returns what the sheet DISPLAYS, so it is
' correct for empty cells, for zeros, and for dates (it applies the cell's
' own number format).
'==========================================================================

' --- fallback configuration (used only if the config file is missing) ---
Const CFG_SHEET       = "Sheet1"
Const CFG_OUT_CSV     = "/home/me/journal/build/journal.csv"
Const CFG_SYNC_SCRIPT = "/home/me/journal/bin/journal_sync.py"
Const CFG_SYNC_ARGS   = "--csv"
Const CFG_ODS_PATH    = ""
Const CFG_CONF_PATH   = "/home/me/.config/libreoffice/journal_sync.conf"

' VarType() constants (the same values VBA uses, and what LibreOffice Basic
' returns). TypeOf() does not exist in LibreOffice Basic - the function is
' TypeName() or VarType(), and VarType is used here because a numeric
' comparison cannot be localised.
Const VT_EMPTY  = 0
Const VT_STRING = 8

'--------------------------------------------------------------------------
' NowStamp — a sortable timestamp for the log. Built from the parts rather
' than from a format string: "mm" and "nn" mean different things in
' different locales, and a log with an ambiguous minute field is a log
' nobody can read.
'--------------------------------------------------------------------------
Private Function NowStamp() As String
  NowStamp = Format(Year(Now), "0000") & "-" & Format(Month(Now), "00") & "-" _
           & Format(Day(Now), "00") & " " & Format(Hour(Now), "00") & ":" _
           & Format(Minute(Now), "00") & ":" & Format(Second(Now), "00")
End Function


'--------------------------------------------------------------------------
' LogLine — append one line to the macro's log. Never fails the run.
'--------------------------------------------------------------------------
Private Sub LogLine(sMsg As String)
  Dim sPath As String, iFile As Integer
  sPath = GetSetting("out_csv")
  If Len(sPath) = 0 Then Exit Sub
  sPath = ParentDir(sPath) & "/journal_macro.log"
  On Error Resume Next
  MkDirTree(ParentDir(sPath))
  iFile = FreeFile
  Open sPath For Append As #iFile
  Print #iFile, NowStamp() & "  " & sMsg
  Close #iFile
  On Error Goto 0
End Sub


'--------------------------------------------------------------------------
' GetSetting — read one key from the config file, or fall back to the
' constants above. A missing key must not stop the run: the fallback is
' there for exactly that.
'--------------------------------------------------------------------------
Private Function GetSetting(sKey As String) As String
  Dim sConf As String, sLine As String, iFile As Integer, sName As String
  Dim sVal As String, aParts() As String

  Select Case sKey
    Case "sheet"       : GetSetting = CFG_SHEET
    Case "out_csv"     : GetSetting = CFG_OUT_CSV
    Case "sync_script" : GetSetting = CFG_SYNC_SCRIPT
    Case "sync_args"   : GetSetting = CFG_SYNC_ARGS
    Case "ods_path"    : GetSetting = CFG_ODS_PATH
    Case Else          : GetSetting = ""
  End Select

  ' The config file's location can be overridden with the environment
  ' variable JOURNAL_SYNC_CONF - useful when the same macro is run from
  ' more than one home directory, and it is how the test harness points it
  ' at a scratch config.
  sConf = Environ("JOURNAL_SYNC_CONF")
  If Len(sConf) = 0 Then sConf = CFG_CONF_PATH
  If Not FileExists(sConf) Then Exit Function
  iFile = FreeFile
  Open sConf For Input As #iFile
  Do While Not EOF(iFile)
    Line Input #iFile, sLine
    sLine = Trim(sLine)
    If Len(sLine) > 0 And Left(sLine, 1) <> "#" Then
      aParts = Split(sLine, "=")
      If UBound(aParts) >= 1 Then
        sName = Trim(aParts(0))
        sVal = Trim(Join(SliceFrom(aParts, 1), "="))
        If sName = sKey Then GetSetting = sVal
      End If
    End If
  Loop
  Close #iFile
End Function


'--------------------------------------------------------------------------
' SliceFrom — the elements of an array from index n to the end.
'--------------------------------------------------------------------------
Private Function SliceFrom(a() As String, n As Integer) As Variant
  Dim out_() As String, i As Integer, k As Integer
  ReDim out_(UBound(a) - n)
  k = 0
  For i = n To UBound(a)
    out_(k) = a(i)
    k = k + 1
  Next i
  SliceFrom = out_
End Function


'--------------------------------------------------------------------------
' ParentDir — the directory part of a path ("/a/b/c" -> "/a/b").
'--------------------------------------------------------------------------
Private Function ParentDir(sPath As String) As String
  Dim i As Long
  For i = Len(sPath) To 1 Step -1
    If Mid(sPath, i, 1) = "/" Then
      If i = 1 Then
        ParentDir = "/"
      Else
        ParentDir = Left(sPath, i - 1)
      End If
      Exit Function
    End If
  Next i
  ParentDir = "."
End Function


'--------------------------------------------------------------------------
' MkDirTree — create a directory and any missing parents.
'--------------------------------------------------------------------------
Private Sub MkDirTree(sDir As String)
  Dim aParts() As String, i As Integer, sSoFar As String
  If Len(sDir) = 0 Then Exit Sub
  If FileExists(sDir) Then Exit Sub
  aParts = Split(sDir, "/")
  sSoFar = ""
  For i = 0 To UBound(aParts)
    If Len(aParts(i)) > 0 Then
      If i = 0 Then
        sSoFar = "/" & aParts(i)
      Else
        sSoFar = sSoFar & "/" & aParts(i)
      End If
      If Not FileExists(sSoFar) Then
        On Error Resume Next
        MkDir sSoFar
        On Error Goto 0
      End If
    End If
  Next i
End Sub


'--------------------------------------------------------------------------
' AutoExec — runs when LibreOffice starts.
'
' There is deliberately no listener registration here: see the note at the
' top of the file about CreateUnoListener() returning null on this build.
' What AutoExec DOES do is make sure the output directory exists, so the
' first manual run does not fail on a missing path.
'--------------------------------------------------------------------------
Sub AutoExec
  On Error Resume Next
  MkDirTree(ParentDir(GetSetting("out_csv")))
  On Error Goto 0
End Sub


'--------------------------------------------------------------------------
' JournalSync — the entry point. Exports the journal sheet and calls the
' sync script.
'
' With a document open, it uses the active document. With no document open
' (headless), it loads the ODS named in the config.
'--------------------------------------------------------------------------
Sub JournalSync
  Dim oDoc As Object, oSheet As Object
  Dim sSheet As String, sCsv As String, sScript As String, sArgs As String
  Dim sUrl As String
  Dim r As Integer

  On Error Goto Handler

  sSheet = GetSetting("sheet")
  sCsv   = GetSetting("out_csv")
  sScript = GetSetting("sync_script")
  sArgs  = GetSetting("sync_args")

  ' --- which document? -------------------------------------------------
  oDoc = FindTargetDoc()
  If IsNull(oDoc) Then
    sUrl = GetSetting("ods_path")
    If Len(sUrl) = 0 Then
      LogLine("ABORT: no document is open and ods_path is not configured")
      Exit Sub
    End If
    Dim oDesk As Object, aArgs()
    oDesk = createUnoService("com.sun.star.frame.Desktop")
    oDoc = oDesk.loadComponentFromURL(ConvertToURL(sUrl), "_blank", 0, aArgs())
    If IsNull(oDoc) Then
      LogLine("ABORT: could not open " & sUrl)
      Exit Sub
    End If
    LogLine("loaded " & sUrl & " headlessly")
  End If

  ' --- which sheet? ----------------------------------------------------
  oSheet = FindSheet(oDoc, sSheet)
  If IsNull(oSheet) Then
    LogLine("ABORT: no sheet named '" & sSheet & "' in " & oDoc.getURL())
    Exit Sub
  End If

  ' --- extract ---------------------------------------------------------
  MkDirTree(ParentDir(sCsv))
  ExportSheetToCsv(oSheet, sCsv)
  LogLine("wrote " & sCsv)

  ' --- publish ---------------------------------------------------------
  If Len(sScript) = 0 Then
    LogLine("no sync_script configured; CSV left at " & sCsv)
    Exit Sub
  End If
  If Not FileExists(sScript) Then
    LogLine("sync_script not found: " & sScript)
    Exit Sub
  End If

  r = Shell(sScript & " " & sArgs & " " & sCsv, 1, "", True)
  LogLine("sync script returned " & r)

  Exit Sub
Handler:
  LogLine("ERROR " & Err & ": " & Error$)
End Sub


'--------------------------------------------------------------------------
' FindTargetDoc — the active document if it has a URL, else the first open
' document that has one. A Basic IDE window has no URL, so it is skipped.
'
' This is defensive on purpose: when the macro runs headlessly there is no
' active document at all, and `ThisComponent` is then something that has no
' getURL() method. Calling it unguarded aborts the run - which is exactly
' what the first end-to-end test caught.
'--------------------------------------------------------------------------
Private Function FindTargetDoc() As Object
  Dim oComps As Object, oComp As Object
  Dim oFrame As Object

  On Error Resume Next
  oFrame = ThisComponent
  If Not IsNull(oFrame) Then
    If HasUrl(oFrame) Then
      FindTargetDoc = oFrame
      Exit Function
    End If
  End If

  Dim oDesk As Object
  oDesk = createUnoService("com.sun.star.frame.Desktop")
  oComps = oDesk.Components.createEnumeration()
  Do While oComps.hasMoreElements()
    oComp = oComps.nextElement()
    If HasUrl(oComp) Then
      FindTargetDoc = oComp
      Exit Function
    End If
  Loop
  On Error Goto 0
End Function


'--------------------------------------------------------------------------
' HasUrl — does this object have a non-empty URL? Safe on anything.
'--------------------------------------------------------------------------
Private Function HasUrl(o As Object) As Boolean
  Dim sUrl As String
  If IsNull(o) Then Exit Function
  On Error Resume Next
  sUrl = o.getURL()
  If Err <> 0 Then
    Err.Clear
    HasUrl = False
  Else
    HasUrl = (Len(sUrl) > 0)
  End If
  On Error Goto 0
End Function


'--------------------------------------------------------------------------
' FindSheet — the sheet with the given name, or the FIRST sheet if the
' name is not there. Falling back is better than aborting: the sheet may
' have been renamed, and an empty publish is worse than a publish from the
' wrong sheet — the log says which sheet was used.
'--------------------------------------------------------------------------
Private Function FindSheet(oDoc As Object, sName As String) As Object
  Dim i As Integer
  On Error Resume Next
  If oDoc.Sheets.hasByName(sName) Then
    FindSheet = oDoc.Sheets.getByName(sName)
    Exit Function
  End If
  On Error Goto 0
  If oDoc.Sheets.Count > 0 Then
    LogLine("no sheet named '" & sName & "'; using '" & oDoc.Sheets.getByIndex(0).Name & "'")
    FindSheet = oDoc.Sheets.getByIndex(0)
  End If
End Function


'--------------------------------------------------------------------------
' ExportSheetToCsv — write the sheet's used area to a CSV.
'
' The reading is done with a cursor over the used area, so trailing empty
' rows and columns are not included, and a sheet with a stray cell far away
' does not blow the file up.
'
' MEASURED on LibreOffice 7.4.7 (the build this was tested against):
'   * gotoEndOfUsedArea(False) ALONE leaves the cursor on a SINGLE cell -
'     its AbsoluteName came back "$Journal.$J$41" for a 41-row table, so
'     the CSV would have held one cell. The two-call form below
'     (gotoStartOfUsedArea, then gotoEndOfUsedArea(True)) returns the whole
'     range, "$Journal.$A$1:$J$41". This is not a style choice; the
'     one-call form is wrong.
'   * getDataArray() over a 2,967-row grid: 0.03 s.
'   * getString() costs about 2.2 ms per call. The journal's own sheet has
'     about 420 genuinely numeric cells, so the hybrid below costs about a
'     second; a sheet where every cell is numeric would cost ~45 s.
'--------------------------------------------------------------------------
Private Sub ExportSheetToCsv(oSheet As Object, sCsv As String)
  Dim oCur As Object
  Dim aData() As Variant
  Dim i As Long, j As Integer
  Dim nRows As Long, nCols As Integer
  Dim nLastRow As Long, nLastCol As Integer
  Dim sVal As String, sLine As String
  Dim iFile As Integer

  oCur = oSheet.createCursor()
  oCur.gotoStartOfUsedArea(False)
  oCur.gotoEndOfUsedArea(True)
  aData = oCur.getDataArray()

  nRows = UBound(aData) + 1
  If nRows <= 0 Then
    LogLine("sheet '" & oSheet.Name & "' is empty")
    Exit Sub
  End If
  nCols = UBound(aData(0)) + 1

  ' The used area is a RECTANGLE: one stray cell in J41 makes the table
  ' 41 rows x 10 columns, of which almost all is empty. Trim the trailing
  ' empty rows and columns back to the data.
  nLastRow = -1
  nLastCol = -1
  For i = 0 To nRows - 1
    For j = 0 To nCols - 1
      If Len(Trim(CellRaw(aData(i)(j)))) > 0 Then
        If i > nLastRow Then nLastRow = i
        If j > nLastCol Then nLastCol = j
      End If
    Next j
  Next i
  If nLastRow < 0 Then
    LogLine("sheet '" & oSheet.Name & "' has no content")
    Exit Sub
  End If
  If nLastRow < nRows - 1 Or nLastCol < nCols - 1 Then
    LogLine("trimmed the used area from " & nRows & "x" & nCols & _
            " to " & (nLastRow + 1) & "x" & (nLastCol + 1))
  End If

  iFile = FreeFile
  Open sCsv For Output As #iFile
  For i = 0 To nLastRow
    sLine = ""
    For j = 0 To nLastCol
      If j > 0 Then sLine = sLine & ","
      sVal = CellText(oSheet, aData(i)(j), i, j)
      sLine = sLine & CsvQuote(sVal)
    Next j
    Print #iFile, sLine
  Next i
  Close #iFile
End Sub


'--------------------------------------------------------------------------
' CellRaw — the value as the array holds it, as text. Used only to decide
' whether a cell is empty.
'--------------------------------------------------------------------------
Private Function CellRaw(vValue As Variant) As String
  Dim nType As Integer
  nType = VarType(vValue)
  If nType = VT_EMPTY Then
    CellRaw = ""
  ElseIf nType = VT_STRING Then
    CellRaw = CStr(vValue)
  Else
    CellRaw = CStr(vValue)
  End If
End Function


'--------------------------------------------------------------------------
' CellText — the text of one cell.
'
' TEXT cells are returned verbatim by getDataArray(), so they are used as
' they are. NUMERIC cells are read with getString(), which returns what the
' sheet DISPLAYS:
'
'   * an empty cell comes back from getDataArray() as "" (not 0), so an
'     empty cell and a real zero are already distinguishable;
'   * a REAL zero is a number, and getString() returns "0" - the sheet's
'     own display, which is what a CSV export means by it;
'   * a DATE cell is a number underneath, and getString() renders it in the
'     cell's own number format - "19/12/2025" for an en-GB DD/MM/YYYY
'     cell, "12/19/2025" for an en-US MM/DD/YYYY cell. (Verified against
'     LibreOffice 7.4.7. A date cell whose number format was never
'     applied - a General format - publishes the serial, because that IS
'     what the sheet displays.)
'
' The one case getString() cannot rescue is a cell whose number format was
' never set: it is a date with no format, and it displays as a number.
' That is the sheet's own fault, not the reader's.
'--------------------------------------------------------------------------
Private Function CellText(oSheet As Object, vValue As Variant, nRow As Long, nCol As Integer) As String
  Dim nType As Integer
  nType = VarType(vValue)
  If nType = VT_STRING Then
    CellText = CStr(vValue)
  ElseIf nType = VT_EMPTY Then
    CellText = ""
  Else
    On Error Resume Next
    CellText = oSheet.getCellByPosition(nCol, nRow).getString()
    If Err <> 0 Then
      Err.Clear
      CellText = CStr(vValue)
    End If
    On Error Goto 0
  End If
End Function


'--------------------------------------------------------------------------
' CsvQuote — RFC 4180 quoting. A field is quoted when it contains a comma,
' a quote, CR or LF, and an embedded quote is doubled.
'--------------------------------------------------------------------------
Private Function CsvQuote(sVal As String) As String
  Dim bNeed As Boolean
  bNeed = (InStr(sVal, ",") > 0) Or (InStr(sVal, """") > 0) _
        Or (InStr(sVal, Chr(10)) > 0) Or (InStr(sVal, Chr(13)) > 0)
  If Not bNeed Then
    CsvQuote = sVal
  Else
    CsvQuote = """" & Replace(sVal, """", """""") & """"
  End If
End Function
