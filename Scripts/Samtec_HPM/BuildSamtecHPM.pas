{ Builds the library named in the LIB line of build_list.txt, which samtec_hpm.py writes.
  The library must already exist as a copy of _TEMPLATE.PcbLib.
  Coordinates in the list are Altium internal units (1/10000 mil).
  Progress and errors go to build_log.txt next to this script. }

Const
    cDir = 'C:\Daten\Claude\ele\altium_lib\Scripts\Samtec_HPM\';

Var
    Log    : TStringList;
    Corner : Integer;

Procedure Say(S : String);
Begin
    Log.Add(S);
    Log.SaveToFile(cDir + 'build_log.txt');
End;

Function Field(S : String, N : Integer) : String;
Var
    I, P : Integer;
Begin
    For I := 1 To N Do
    Begin
        P := Pos('|', S);
        If P = 0 Then S := '' Else S := Copy(S, P + 1, Length(S));
    End;
    P := Pos('|', S);
    If P > 0 Then S := Copy(S, 1, P - 1);
    Result := S;
End;

Function Num(S : String, N : Integer) : Integer;
Begin
    Result := StrToInt(Field(S, N));
End;

Function LayerOf(S : String) : TLayer;
Begin
    Result := eMultiLayer;
    If S = 'TOP'  Then Result := eTopLayer;
    If S = 'BOT'  Then Result := eBottomLayer;
    If S = 'TOVL' Then Result := eTopOverlay;
    If S = 'BOVL' Then Result := eBottomOverlay;
    If S = 'M11'  Then Result := eMechanical11;
    If S = 'M12'  Then Result := eMechanical12;
End;

Procedure AddTo(Comp : IPCB_LibComponent, Prim : IPCB_Primitive);
Begin
    Comp.AddPCBObject(Prim);
    PCBServer.SendMessageToRobots(Comp.I_ObjectAddress, c_Broadcast,
        PCBM_BoardRegisteration, Prim.I_ObjectAddress);
End;

Procedure AddPad(Comp : IPCB_LibComponent, S : String);
Var
    Pad : IPCB_Pad;
Begin
    Pad := PCBServer.PCBObjectFactory(ePadObject, eNoDimension, eCreate_Default);
    Pad.Mode     := ePadMode_Simple;
    Pad.Layer    := LayerOf(Field(S, 2));
    Pad.X        := Num(S, 3);
    Pad.Y        := Num(S, 4);
    Pad.TopXSize := Num(S, 5);
    Pad.TopYSize := Num(S, 6);
    Pad.HoleSize := Num(S, 7);
    If Field(S, 1) = 'M' Then Pad.Plated := False;      { mechanical hole, no copper }
    If Num(S, 8) <> 0 Then Pad.XPadOffset[eTopLayer] := Num(S, 8);
    If Num(S, 7) = 0 Then
    Begin
        Pad.TopShape := eRoundedRectangular;
        Pad.StackCRPctOnLayer[eTopLayer] := Corner;
    End
    Else
        Pad.TopShape := eRounded;
    Pad.Name     := Field(S, 1);
    AddTo(Comp, Pad);
End;

Procedure AddTrack(Comp : IPCB_LibComponent, S : String);
Var
    T : IPCB_Track;
Begin
    T := PCBServer.PCBObjectFactory(eTrackObject, eNoDimension, eCreate_Default);
    T.Layer := LayerOf(Field(S, 1));
    T.X1    := Num(S, 2);
    T.Y1    := Num(S, 3);
    T.X2    := Num(S, 4);
    T.Y2    := Num(S, 5);
    T.Width := Num(S, 6);
    AddTo(Comp, T);
End;

{ TrueType, justified centre-centre, rotated 270 degrees. Placed by its corner:
  Altium derives the snap point (fields 4 and 5 of the list) from the justification. }
Procedure AddText(Comp : IPCB_LibComponent, S : String);
Var
    T : IPCB_Text;
Begin
    T := PCBServer.PCBObjectFactory(eTextObject, eNoDimension, eCreate_Default);
    T.Layer      := LayerOf(Field(S, 1));
    T.XLocation  := Num(S, 2);
    T.YLocation  := Num(S, 3);
    T.Size       := Num(S, 6);
    T.Width      := Num(S, 7);
    T.Text       := Field(S, 8);
    T.UseTTFonts := True;
    T.FontName   := 'Arial';
    T.Rotation   := 270;
    T.MirrorFlag := (Field(S, 1) = 'BOVL') Or (Field(S, 1) = 'M12');
    T.TTFInvertedTextJustify := eAutoPos_CenterCenter;
    T.AdvanceSnapping := True;
    AddTo(Comp, T);
End;

Procedure AddModel(Comp : IPCB_LibComponent, FileName : String);
Var
    Body  : IPCB_ComponentBody;
    Model : IPCB_Model;
Begin
    Body  := PCBServer.PCBObjectFactory(eComponentBodyObject, eNoDimension, eCreate_Default);
    Model := Body.ModelFactory_FromFilename(FileName, False);
    If Model = Nil Then
    Begin
        Say('ERROR model not loaded: ' + FileName);
        Exit;
    End;
    Model.SetState(0, 0, 0, 0);
    Body.Model := Model;
    Body.SetState_FromModel;
    Body.Layer := eMechanical13;
    AddTo(Comp, Body);
End;

Procedure Run;
Var
    List : TStringList;
    Doc  : IServerDocument;
    Lib  : IPCB_Library;
    Comp : IPCB_LibComponent;
    Old  : IPCB_LibComponent;
    I    : Integer;
    S, K : String;
Begin
    Log := TStringList.Create;
    Say('start');
    List := TStringList.Create;
    List.LoadFromFile(cDir + 'build_list.txt');

    Doc := Client.OpenDocument('PCBLIB', Field(List[0], 1));
    If Doc = Nil Then
    Begin
        Say('ERROR library not opened');
        Exit;
    End;
    Client.ShowDocument(Doc);
    Lib := PCBServer.GetCurrentPCBLibrary;
    If Lib = Nil Then
    Begin
        Say('ERROR no current library');
        Exit;
    End;
    Say('library ' + Lib.Board.FileName);
    Old := Lib.GetComponentByName('PCBComponent_1');

    For I := 1 To List.Count - 1 Do
    Begin
        S := List[I];
        K := Field(S, 0);
        If K = 'RADIUS' Then Corner := Num(S, 1);
        If K = 'CMP' Then
        Begin
            PCBServer.PreProcess;
            Comp := PCBServer.CreatePCBLibComp;
            Comp.Name := Field(S, 1);
            Lib.RegisterComponent(Comp);
            Comp.Description := Field(S, 2);
            Comp.Height := Num(S, 3);
        End;
        If K = 'PAD'  Then AddPad(Comp, S);
        If K = 'TRK'  Then AddTrack(Comp, S);
        If K = 'TXT'  Then AddText(Comp, S);
        If K = 'STEP' Then AddModel(Comp, Field(S, 1));
        If K = 'END'  Then
        Begin
            PCBServer.SendMessageToRobots(Lib.Board.I_ObjectAddress, c_Broadcast,
                PCBM_BoardRegisteration, Comp.I_ObjectAddress);
            PCBServer.PostProcess;
            Lib.CurrentComponent := Comp;
            Say('built ' + Comp.Name);
        End;
    End;

    { the template's empty footprint }
    If Old <> Nil Then
    Begin
        Lib.DeRegisterComponent(Old);
        PCBServer.DestroyPCBLibComp(Old);
        Say('removed PCBComponent_1');
    End;

    Lib.Board.ViewManager_FullUpdate;
    Doc.SetModified(True);
    If Doc.DoFileSave('PCBLIB') Then Say('saved') Else Say('ERROR not saved');
    Say('done');
End;
