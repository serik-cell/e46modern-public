using System;
using System.Text;
using System.Windows.Forms;
using System.Runtime.InteropServices;

public static class E46Console {
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h,StringBuilder name,int len);
    [DllImport("user32.dll")] static extern IntPtr SetParent(IntPtr h,IntPtr parent);
    [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr h);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h,int field);
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr h,int field,int value);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int ht,uint flags);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h,uint msg,IntPtr w,IntPtr l);
    [DllImport("user32.dll")] static extern IntPtr SetFocus(IntPtr h);

    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h,uint flag);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll",CharSet=CharSet.Unicode,EntryPoint="PostMessageW",ExactSpelling=true)]
    static extern bool PostCharacter(IntPtr h,uint msg,IntPtr code,IntPtr repeat);

    public static bool Active(IntPtr h,uint pid,IntPtr panel,IntPtr root) {
        return root != IntPtr.Zero && Matches(h,pid,panel) && IsWindowVisible(h)
            && GetAncestor(h,2)==root && GetForegroundWindow()==root;
    }
    static bool QueueText(IntPtr h,string text) {
        foreach (char ch in text) {
            if (!PostCharacter(h,0x102,(IntPtr)ch,(IntPtr)1)) return false;
        }
        return true;
    }
    public static bool Paste(IntPtr h,uint pid,IntPtr panel,IntPtr root,string text) {
        if (String.IsNullOrEmpty(text) || text.Length > 7000 || !Active(h,pid,panel,root))
            return false;
        foreach (char ch in text) if (Char.IsControl(ch) && ch!='\n') return false;
        bool sent=false, ended=false;
        try {
            sent=QueueText(h,"\x1b[200~") && QueueText(h,text);
        } finally {
            if (Matches(h,pid,panel)) ended=QueueText(h,"\x1b[201~");
        }
        return sent && ended;
    }

    const int Style = -16, Child = 0x40000000;
    const uint AsyncResize = 0x4000 | 0x20 | 0x10 | 0x04; // async, frame, no activation or z-order
    public static bool Matches(IntPtr h, uint pid, IntPtr parent) {
        if (h == IntPtr.Zero || pid == 0 || GetParent(h) != parent) return false;
        uint owner;
        var name = new StringBuilder(64);
        return GetWindowThreadProcessId(h,out owner) != 0 && owner == pid
            && GetClassName(h,name,64) > 0 && name.ToString() == "ConsoleWindowClass";
    }
    public static int Attach(IntPtr h,uint pid,IntPtr parent) {
        if (parent == IntPtr.Zero || !Matches(h,pid,IntPtr.Zero) || !IsWindowVisible(h))
            throw new InvalidOperationException();
        int style=GetWindowLong(h,Style);
        int mask=unchecked((int)0x80CF0000); // popup, caption, frame and system buttons
        if (SetWindowLong(h,Style,(style & ~mask) | Child)==0)
            throw new InvalidOperationException();
        SetParent(h,parent);
        if (!Matches(h,pid,parent)) {
            SetWindowLong(h,Style,style);
            throw new InvalidOperationException();
        }
        return style;
    }
    public static void Resize(IntPtr h,uint pid,IntPtr parent,int w,int ht) {
        if (w>0 && ht>0 && Matches(h,pid,parent))
            SetWindowPos(h,IntPtr.Zero,0,0,w,ht,AsyncResize);
    }
    [StructLayout(LayoutKind.Sequential)]
    struct GuiInfo {
        public int size, flags;
        public IntPtr active, focus, capture, menu, move, caret;
        public int left, top, right, bottom;
    }
    [DllImport("user32.dll")] static extern bool GetGUIThreadInfo(uint thread,ref GuiInfo info);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr h);
    public static bool HasFocus(IntPtr h,uint pid,IntPtr parent,IntPtr root) {
        if (!Active(h,pid,parent,root)) return false;
        // The console's reported process can be the WSL client. Query the
        // foreground input queue and compare its focused HWND to the verified child.
        var info = new GuiInfo { size = Marshal.SizeOf<GuiInfo>() };
        return GetGUIThreadInfo(0,ref info) && info.focus==h;
    }
    public static void Focus(IntPtr h,uint pid,IntPtr parent,IntPtr root) {
        if (Active(h,pid,parent,root) && IsWindowEnabled(h) && IsWindowEnabled(root)
            && !HasFocus(h,pid,parent,root)) SetFocus(h);
    }
    public static bool Close(IntPtr h,uint pid,IntPtr parent) {
        return Matches(h,pid,parent) && PostMessage(h,0x10,IntPtr.Zero,IntPtr.Zero);
    }
    public static bool Release(IntPtr h,uint pid,IntPtr parent,int originalStyle) {
        if (!Matches(h,pid,parent)) return false;
        if (SetParent(h,IntPtr.Zero) == IntPtr.Zero) return false;
        SetWindowLong(h,Style,originalStyle);
        if (!Matches(h,pid,IntPtr.Zero)) return false;
        return SetWindowPos(h,IntPtr.Zero,60,60,900,520,AsyncResize | 0x40);
    }
}

public sealed class E46Panel : Panel {
    public event EventHandler ConsoleClicked;
    protected override void WndProc(ref Message m) {
        // WM_PARENTNOTIFY carries the native child click missed by Panel.Click.
        bool click = m.Msg == 0x210 && (m.WParam.ToInt64() & 65535) == 0x201;
        base.WndProc(ref m);
        if (click) ConsoleClicked?.Invoke(this, EventArgs.Empty);
    }
}
