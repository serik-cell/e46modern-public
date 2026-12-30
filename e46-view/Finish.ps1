using namespace System.Windows
using namespace System.Windows.Media
using namespace System.Windows.Media.Imaging

# Tile a fixed luminance pattern, avoiding per-frame effects on the terminal host.
function New-TrimGrain {
    $random=[Random]::new(46)
    $grain=[byte[]]::new(96*96)
    $random.NextBytes($grain)
    $texture=[BitmapSource]::Create(96,96,96,96,[PixelFormats]::Gray8,$null,$grain,96)
    $texture.Freeze()
    $brush=[ImageBrush]::new($texture)
    $brush.ViewportUnits='Absolute'
    $brush.Viewport=[Rect]::new(0,0,96,96)
    $brush.TileMode='Tile'
    $brush.Opacity=0.042
    $brush.Freeze()
    return $brush
}
$ui.Grain.Fill=New-TrimGrain
$ui.StudioGrain.Fill=$ui.Grain.Fill
$window.Add_SizeChanged({
    $ui.Brand.Visibility=if($window.ActualWidth -lt 1060){'Collapsed'}else{'Visible'}
})

# Keep labels readable when the terminal shares the window.
function Set-OverviewSize([bool]$narrow) {
    $grid=$ui.OverviewGrid
    if($narrow){
        $grid.Width=640
        $rows=142,42,216,231
        $ui.Car.Width=330
        $ui.Car.Height=120
        $ui.Car.Margin='0,0,8,0'
        $ui.Identity.LayoutTransform=[ScaleTransform]::new(.75,.75)
        $ui.Identity.Margin='16,0,0,0'
        $ui.Contact.FontSize=16
        $ui.Metrics.Columns=2
        $ui.Stored.FontSize=14
        $ui.FaultBox.Padding=$ui.SoftwareBox.Padding='13,11'
    }else{
        $grid.Width=1080
        $rows=204,43,104,183
        $ui.Car.Width=623
        $ui.Car.Height=196
        $ui.Car.Margin='0,0,19,0'
        $ui.Identity.LayoutTransform=[Transform]::Identity
        $ui.Identity.Margin='26,0,0,0'
        $ui.Contact.FontSize=13
        $ui.Metrics.Columns=4
        $ui.Stored.FontSize=16
        $ui.FaultBox.Padding=$ui.SoftwareBox.Padding='19,13'
    }
    $grid.Height=($rows | Measure-Object -Sum).Sum
    for($i=0;$i -lt $rows.Count;$i++){
        $grid.RowDefinitions[$i].Height=[GridLength]::new($rows[$i])
    }
}
$ui.WorkArea.Add_SizeChanged({
    if($ui.WorkArea.ActualHeight -gt 0){
        $narrow=$ui.WorkArea.ActualWidth -lt 1.4*$ui.WorkArea.ActualHeight
        if($narrow -ne ($ui.Metrics.Columns -eq 2)){Set-OverviewSize $narrow}
    }
})

# Illustration only. The six shades run from the sill shadow to the roof highlight.
$finishes=[ordered]@{
    'Silvergrå'=$null
    'Grafitgrå'='171B21 2D333B 434D59 697482 A7B2BE DCE2EB'
    'Svart'='07090C 101419 1B2027 323943 6E7884 B0B9C1'
    'Vit'='49535F 828B93 B5BEC4 E6E7E5 F7F9FA FFFFFF'
    'Mörkblå'='071026 0E1E3D 1A3359 345884 82A4CD DCE9FF'
    'Blå'='06143A 132F67 1D4B9D 3178CF 7CBBFF E5F3FF'
    'Grön'='041713 092A25 124137 256452 7CB29C DAEEE5'
    'Vinröd'='260B12 42131B 6E1A2A 962C40 CE7383 FFE2DC'
    'Röd'='40090C 781317 AC181E D93634 FF8975 FFE4D9'
    'Guldbeige'='352B20 625341 917C60 C4AC87 E8D9BE FFF6EA'
}
$finishFile="$base\dashboard-paint.txt"
function Set-Paint([string]$name) {
    if(!$finishes.Contains($name)){return}
    $paint=$car.Resources['paint'].Clone()
    $trim=$window.Resources['Trim'].Clone()
    if($finishes[$name]){
        $tones=$finishes[$name].Split(' ')
        $body=5,3,1,3,5,3,4,3,2,1,2,0,3
        $edge=1,4,2,1,3,2
        for($i=0;$i -lt $body.Count;$i++){$paint.GradientStops[$i].Color='#'+$tones[$body[$i]]}
        for($i=0;$i -lt $edge.Count;$i++){$trim.GradientStops[$i].Color='#'+$tones[$edge[$i]]}
    }
    $car.FindName('Bodywork').Fill=$paint
    $car.FindName('Mirror').Fill=$paint
    $ui.DashTrim.Fill=$trim
    $ui.PaintSwatch.Background=$paint
    $ui.PaintChoice.ToolTip="Välj lackfärg · $name"
    foreach($option in $ui.PaintChoice.ContextMenu.Items){$option.IsChecked=$option.Header -eq $name}
}
$paintMenu=[Controls.ContextMenu]::new()
foreach($name in $finishes.Keys){
    $option=[Controls.MenuItem]::new()
    $option.Header=$name
    $option.Add_Click({
        Set-Paint $this.Header
        try{[IO.File]::WriteAllText($finishFile,$this.Header)}
        catch{$ui.Status.Text='Färgvalet gäller tills du stänger appen. Kunde inte spara det.'}
    })
    [void]$paintMenu.Items.Add($option)
}
$ui.PaintChoice.ContextMenu=$paintMenu
$ui.PaintChoice.Add_Click({
    $this.ContextMenu.PlacementTarget=$this
    $this.ContextMenu.Placement='Bottom'
    $this.ContextMenu.IsOpen=$true
})
$finish='Silvergrå'
try{
    $savedPaint=[IO.File]::ReadAllText($finishFile)
    if($finishes.Contains($savedPaint)){$finish=$savedPaint}
}catch{} # The first start has no saved colour.
Set-Paint $finish
