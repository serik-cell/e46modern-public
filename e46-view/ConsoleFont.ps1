# A private short-lived process joins only the selected app-owned console.
# Leave the dashboard's own standard handles and the user's defaults alone.
param([uint32]$Client,[long]$WindowHandle,[string]$Face,[int]$Height)
$ErrorActionPreference='Stop'
if(!$Client -or !$WindowHandle -or $Height -notin 14,16,18,20,22,24){exit 2}
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
public static class ConsoleFont {
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    struct FontInfo {
        public int size, index;
        public short width, height;
        public int family, weight;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=32)] public string name;
    }
    [DllImport("kernel32.dll")] static extern bool FreeConsole();
    [DllImport("kernel32.dll")] static extern bool AttachConsole(uint id);
    [DllImport("kernel32.dll")] static extern IntPtr GetConsoleWindow();
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode)]
    static extern SafeFileHandle CreateFile(string path,uint access,int share,IntPtr security,int mode,int flags,IntPtr template);
    [DllImport("kernel32.dll")] static extern bool GetCurrentConsoleFontEx(SafeFileHandle h,bool max,ref FontInfo font);
    [DllImport("kernel32.dll")] static extern bool SetCurrentConsoleFontEx(SafeFileHandle h,bool max,ref FontInfo font);
    public static bool Apply(uint id,IntPtr expected,string name,short height) {
        FreeConsole();
        if(!AttachConsole(id)) return false;
        try {
            if(GetConsoleWindow()!=expected) return false;
            using(var h=CreateFile("CONOUT$",0xc0000000,3,IntPtr.Zero,3,0,IntPtr.Zero)) {
                FontInfo info=new FontInfo {size=Marshal.SizeOf<FontInfo>()};
                if(h.IsInvalid || !GetCurrentConsoleFontEx(h,false,ref info)) return false;
                info.name=name;
                info.height=height;
                info.width=0;
                info.family=54;
                info.weight=400;
                info.index=0;
                if(!SetCurrentConsoleFontEx(h,false,ref info)) return false;
                if(!GetCurrentConsoleFontEx(h,false,ref info)) return false;
                return info.name==name && info.height==height;
            }
        } finally { FreeConsole(); }
    }
}
'@
if(![ConsoleFont]::Apply($Client,[IntPtr]$WindowHandle,$Face,$Height)){exit 1}
