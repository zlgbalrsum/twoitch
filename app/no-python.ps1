# 파이썬이 없는 PC 에 띄우는 안내 창. 색과 모서리는 web/theme.css 의 밤 판과 같아요.
param([string]$Again = "", [string]$Shot = "")
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
[xml]$look = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="투위치 준비" Width="500" SizeToContent="Height" WindowStartupLocation="CenterScreen" WindowStyle="None"
        AllowsTransparency="True" Background="Transparent" ResizeMode="CanMinimize" FontFamily="Pretendard, Malgun Gothic" FontSize="15">
  <Window.Resources>
    <Style TargetType="Button">
      <Setter Property="Foreground" Value="#e9e8f3"/><Setter Property="Background" Value="#171820"/><Setter Property="BorderBrush" Value="#58536d"/>
      <Setter Property="Height" Value="36"/><Setter Property="Padding" Value="14,0"/><Setter Property="Margin" Value="8,0,0,0"/><Setter Property="Cursor" Value="Hand"/>
      <Setter Property="FocusVisualStyle" Value="{x:Null}"/>
      <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="Button">
        <Border x:Name="b" CornerRadius="8" BorderThickness="1" BorderBrush="{TemplateBinding BorderBrush}" Background="{TemplateBinding Background}" Padding="{TemplateBinding Padding}">
          <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/></Border>
        <ControlTemplate.Triggers>
          <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="b" Property="Opacity" Value=".84"/></Trigger>
          <Trigger Property="IsKeyboardFocused" Value="True"><Setter TargetName="b" Property="BorderBrush" Value="#c6a2ff"/><Setter TargetName="b" Property="BorderThickness" Value="2"/></Trigger>
        </ControlTemplate.Triggers></ControlTemplate></Setter.Value></Setter>
    </Style>
  </Window.Resources>
  <Border Background="#171922" BorderBrush="#554e6e" BorderThickness="1" CornerRadius="11">
    <StackPanel>
      <Border x:Name="Bar" Background="#140e24" CornerRadius="10,10,0,0" BorderBrush="#9146ff" BorderThickness="0,0,0,2" Height="52">
        <Grid Margin="20,0,8,0">
          <TextBlock VerticalAlignment="Center" FontSize="21" FontWeight="ExtraBold" FontStyle="Italic" Foreground="#ece7f8">TWO<Run Foreground="#b18bff">ITCH</Run></TextBlock>
          <Button x:Name="Shut" HorizontalAlignment="Right" Width="38" Padding="0" Background="Transparent" BorderBrush="Transparent" AutomationProperties.Name="닫기">
            <Path Data="M0,0 L10,10 M10,0 L0,10" Stroke="#ece7f8" StrokeThickness="1.7"/></Button>
        </Grid></Border>
      <StackPanel Margin="24,22,24,20">
        <TextBlock x:Name="Head" FontSize="23" FontWeight="Bold" Foreground="#f2958d" TextWrapping="Wrap">파이썬을 찾지 못했어요</TextBlock>
        <TextBlock Foreground="#e9e8f3" TextWrapping="Wrap" LineHeight="25" Margin="0,12,0,0">투위치는 Python 3.11 이상이 있어야 켜져요.<LineBreak/>1. 아래 단추로 공식 사이트를 열어 Python을 받아 주세요.<LineBreak/>2. 설치 첫 화면에서 「Add python.exe to PATH」에 체크해 주세요.<LineBreak/>3. 설치가 끝나면 「다시 하기」를 눌러 주세요.</TextBlock>
        <StackPanel Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,22,0,0">
          <Button x:Name="Close">닫기</Button><Button x:Name="Retry">다시 하기</Button>
          <Button x:Name="Get" Background="#9146ff" BorderBrush="#9146ff" Foreground="#ffffff">Python 받는 곳 열기</Button>
        </StackPanel></StackPanel></StackPanel></Border>
</Window>
'@
$window = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $look))
$at = { param($name) $window.FindName($name) }
(& $at Bar).Add_MouseLeftButtonDown({ $window.DragMove() })
foreach ($name in "Close", "Shut") { (& $at $name).Add_Click({ $window.Close() }) }
(& $at Get).Add_Click({ Start-Process "https://www.python.org/downloads/" })
(& $at Retry).Add_Click({
  $window.Close()
  if ($Again) { Start-Process -FilePath $env:ComSpec -ArgumentList "/c", "`"`"$Again`"`"" -WindowStyle Hidden }
})
$window.Add_KeyDown({ if ($_.Key -eq "Escape") { $window.Close() } })
$window.Add_ContentRendered({ (& $at Get).Focus() | Out-Null })
if ($Shot) {
  # 시험에서는 창을 띄우지 않고 그림으로만 남겨요.
  $body = $window.Content; $window.Content = $null
  $body.Width = 500
  $body.Resources = $window.Resources
  [Windows.Documents.TextElement]::SetFontFamily($body, $window.FontFamily)
  [Windows.Documents.TextElement]::SetFontSize($body, 15)
  $body.Measure((New-Object Windows.Size 500, 900)); $body.Arrange((New-Object Windows.Rect $body.DesiredSize)); $body.UpdateLayout()
  $image = New-Object Windows.Media.Imaging.RenderTargetBitmap 1000, ([int]($body.ActualHeight * 2)), 192, 192, ([Windows.Media.PixelFormats]::Pbgra32)
  $image.Render($body)
  $save = New-Object Windows.Media.Imaging.PngBitmapEncoder
  $save.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($image))
  $file = [IO.File]::Create($Shot); $save.Save($file); $file.Close()
} else { $window.ShowDialog() | Out-Null }
