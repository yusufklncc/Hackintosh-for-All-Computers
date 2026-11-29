# Tüm Bilgisayarlar İçin macOS

[English](README.md) · **Türkçe**

<p align="center">
  <img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/All%20macOS.png" alt="macOS, Yosemite'den Tahoe'ya">
</p>

<p align="center">
  <b><a href="https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/">Site</a></b> &nbsp;·&nbsp;
  <b><a href="https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/app/">Rehber</a></b> &nbsp;·&nbsp;
  <a href="../../releases/latest">İndir</a>
</p>

**Tek bir program makinenizi okur, macOS'un her parçayla ne yapabildiğini söyler,
gereken OpenCore EFI klasörünü yazar ve macOS'la birlikte USB belleğe koyar.**
Windows, macOS ve Linux'ta çalışır, yanına kurulacak bir şey yoktur.

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/machine-light.png"><img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/machine.png" alt="Machine paneli"></picture>
</p>

> [!NOTE]
> macOS'un çalışıp çalışmayacağı donanıma bağlı. Program bildiğini söyler;
> buradaki hiçbir tablonun bir şey söylemediği yerde `unknown` der, bu çalışmadığı
> anlamına gelmez.

## İndirin

| | |
|---|---|
| **Windows** | [`HackintoshEFIBuilder-win-x64.zip`](../../releases/latest/download/HackintoshEFIBuilder-win-x64.zip) - istediğiniz yere çıkarın, `HackintoshEFIBuilder.exe`'yi çalıştırın |
| **macOS** | [Apple silicon](../../releases/latest/download/HackintoshEFIBuilder-osx-arm64.zip) ya da [Intel](../../releases/latest/download/HackintoshEFIBuilder-osx-x64.zip) - çıkarın, `.app`'i Uygulamalar'a sürükleyin, açın |
| **Linux** | [`HackintoshEFIBuilder-linux-x64.AppImage`](../../releases/latest/download/HackintoshEFIBuilder-linux-x64.AppImage) - `chmod +x` verin ve çalıştırın |

Her pakette iki program var: pencere ve onun çalıştırdığı derleyici
`EFIBuilderEngine`. İkisini bir arada tutun. .NET, Python ya da başka bir çalışma
zamanı gerekmez.

> [!IMPORTANT]
> Programlar imzalı değil, bu yüzden **ilk çalıştırma Windows'ta ve macOS'ta
> reddedilir**. Windows'ta Smart App Control'ü kapatmanız, macOS'ta bir kez açmayı
> deneyip Gizlilik ve Güvenlik'ten izin vermeniz gerekir. Adımlar
> [Sisteminiz engellerse](https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/blocked/) sayfasında.

## Ne yapar

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/built-light.png"><img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/built.png" alt="Derleme bitince EFI paneli" width="49%"></picture>
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/usb-light.png"><img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/usb.png" alt="USB stick paneli" width="49%"></picture>
</p>

- **Machine** - her parça, onu süren kext, makinenin çalıştırabildiği macOS
  sürümleri ve iki ucu belirleyen parçalar. Seri numarası içermeyen bir rapor
  kaydeder; böylece başka yerdeki bir bilgisayar için de EFI hazırlanır.
- **EFI** - her seferinde tek soru. Algılanan cevap işaretlidir, seçim sizindir;
  iki uzman sorusu, siz istemedikçe algılanan cevabı alır. Her cevaba dönülebilir.
- **USB stick** - macOS'u belleğe koymanın üç yolu: Apple'ın recovery'si, interneti
  olmayan makine için bütün yükleyici, ya da Mac'te hazırlanan yükleyici imajı.
- **Compatible Hardware** - 8 kategoride 738 aygıt ve buradan kimsenin yazmadığı
  sürücüler için bir Community sekmesi: kendi sözleriyle, siz evet demeden
  eklenmez, tek düğmeyle geri çıkarılır.
- **Kexts** - içinde gelen 42 kext ve üstlendikleri 533 aygıt kimliği.
- **About** - her cevabın nereden geldiği ve güncellemeler.

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/hardware-light.png"><img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/hardware.png" alt="Compatible Hardware paneli" width="49%"></picture>
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/community-light.png"><img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/community.png" alt="Community sekmesi" width="49%"></picture>
</p>

Pencere, derleyicinin hiçbir parçasını yeniden yazmaz: terminaldeki programı
çalıştırıp cevaplarını çizer. Buradaki her şey [penceresiz de](https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/terminal/) yapılabilir.

## Ne zaman internete bağlanır

EFI hazırlamak internet gerektirmez. Program açılışta bir kez, GitHub'a yeni bir
derleme olup olmadığını sormak için bağlanır; **About**'tan kapatılır. Bunun dışında
yalnızca indirmesini istediğiniz şeyler için: Apple'dan macOS ve recovery,
UnPlugged, güncelleme, bir topluluk sürücüsü ya da içerideki derlemenin
kapsamadığı bir macOS için Intel Wi-Fi. [Listenin tamamı](https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/app/#ne-zaman-internete-bağlanır).

Burada Apple'a ait hiçbir şey dağıtılmaz: ne yükleyici, ne BaseSystem, ne imaj.

## Rehber

Baştan sona, Türkçe ve İngilizce:
[uygulama](https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/app/) ·
[EFI'nizi alın](https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/efi/) ·
[USB belleği hazırlayın](https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/usb/) ·
[internet gerektirmeyen bellek](https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/offline/) ·
[BIOS ayarları](https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/bios/) ·
[kurulum](https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/installation/) ·
[kurulumdan sonra](https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/post-installation/) ·
[uyumluluk](https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/compatibility/)

Bir sorun yaşarsanız elinizde ne olduğunu ve ne olduğunu yazarak issue açın. Machine
panelindeki **Save this machine's report**, içinde seri numarası olmayan bir
`machine.json` yazar; onu eklemek tahmini cevaba çevirir.

<br>

<h1> Donate - Bağış </h1>
<p align="center">
<a href="https://raw.githubusercontent.com/yusufklncc/yusufklncc/main/Donate%20-%20Ba%C4%9F%C4%B1%C5%9F.md">
  <img src="https://raw.githubusercontent.com/yusufklncc/yusufklncc/main/Resources/Donate.png" width="300"></a>
</p>
