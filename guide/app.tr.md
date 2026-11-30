---
title: Uygulama
---

# Uygulama

Her şey tek indirmede.
[Releases](https://github.com/yusufklncc/Hackintosh-for-All-Computers/releases)
sayfasından sisteminize uygun paketi alın, açın ve çalıştırın.

=== "Windows"

    `HackintoshEFIBuilder-win-x64.zip`

    İstediğiniz yere çıkarın ve `HackintoshEFIBuilder.exe` dosyasını
    çalıştırın.

=== "macOS"

    Apple silicon için `HackintoshEFIBuilder-osx-arm64.zip`, Intel için
    `HackintoshEFIBuilder-osx-x64.zip`.

    Çıkarın, `Hackintosh EFI Builder.app` dosyasını **Uygulamalar** klasörüne
    sürükleyin ve oradan açın.

=== "Linux"

    `HackintoshEFIBuilder-linux-x64.AppImage`

    ```
    chmod +x HackintoshEFIBuilder-linux-x64.AppImage
    ./HackintoshEFIBuilder-linux-x64.AppImage
    ```

    Ya da `HackintoshEFIBuilder-linux-x64.zip`, açıp çalıştırarak.

.NET yok, Python yok, hiçbir çalışma zamanı gerekmiyor. Her paket iki program
taşır: pencere olan `HackintoshEFIBuilder` ve onun çalıştırdığı derleyici
`EFIBuilderEngine`. İkisini bir arada tutun.

Pencere, derleyicinin hiçbir parçasını yeniden yazmaz. Terminalin çalıştırdığı
programın aynısını çalıştırıp cevaplarını çizer; yani buradaki bir ekran,
konsolun söylemeyeceği bir şeyi söyleyemez.

!!! warning "İlk çalıştırma hem Windows'ta hem macOS'ta reddedilir"
    İki program da Microsoft veya Apple'a her yıl ödeme yapan bir şirket
    tarafından imzalanmış değil. Her sistemde bir iletişim kutusu demek bu;
    adımlar [Sisteminiz engellerse](blocked.md) sayfasında.

## Altı panel

İşin sırasıyla — makine, onun EFI'si, açıldığı bellek — ve ardından bir şeylere
bakmak için üç panel.

### Machine

Programın açıldığı yer: model adı, her parçanın ne olduğu, macOS'un onu sürüp
sürmediği, hangi kext'in sürdüğü, ve bu donanımın açabileceği en eski macOS ile
o sınırı koyan parça.

`unknown`, buradaki hiçbir tablonun o aygıtı tanımadığı anlamına gelir —
çalışmadığı anlamına değil.

Tablonun altındaki **Save this machine's report** bu makineyi tek bir JSON
dosyasına okur, Windows ve Linux'ta ACPI tablolarını da yanındaki `ACPI`
klasörüne kaydeder — kurulumu hazırlayacağınız bilgisayara ikisini birlikte
taşıyın. JSON'da seri numarası yoktur; yardım eden birine göndermeniz güvenlidir.
Tablolar ise firmware'in kendisidir: Windows lisansını taşıyan ikisi, `MSDM` ve
`SLIC`, dışarıda bırakılır; kalanlar yine de üreticiyi ve anakartı adıyla anabilir.
**Open a report** öbür yarısıdır: panel o makineyi gösterir, EFI paneli — raporun
yanındaysa tablolarla birlikte — ve USB stick paneli de o makine için konuşur.

[Başka bir makine için kurmak :material-arrow-right:](another-machine.md){ .md-button }

![Machine paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/machine.png#only-dark)
![Machine paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/machine-light.png#only-light)

### EFI

Soruları tek tek sorar ve EFI klasörünü yazar. Makine bir şeyi söyleyebiliyorsa
seçenek *detected* diye işaretlenir, seçimi yine siz yaparsınız; framebuffer
sorusu, **Advanced** işaretli değilse algılanan cevabı alır. Her cevaba
dönülebilir. Sonunda ne yazıldığını ve elle ne kaldığını gösterir.

[EFI'nizi alın :material-arrow-right:](efi.md){ .md-button }

![EFI paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/builder.png#only-dark)
![EFI paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/builder-light.png#only-light)

### USB stick

macOS'u ve EFI'yi belleğe üç adımda koyar: macOS belleğe nasıl gelecek, hangi
macOS, hangi bellek. İlk adım üç yol sunar ve kurulum yapılacak makineye uyanı
işaretler:

- **Recovery** — açılıp macOS'un kalanını kurulum sırasında indiren yaklaşık 700
  MB; o makinenin macOS'un sürdüğü bir ağ kartı olmalı. Doğrudan belleğe, EFI'nin
  yanına indirilir.
- **No network** — Apple'ın bütün yükleyicisi ve UnPlugged; macOS'un kullanabileceği
  bir ağı olmayan makine için. Bkz. [İnternet gerektirmeyen bellek](offline.md).
- **Installer image** — bir Install macOS uygulamasından, legacy BIOS açılışıyla,
  balenaEtcher'ın her belleğe yazdığı bir imaj. Yalnızca macOS'ta, çünkü Apple'ın
  `createinstallmedia`'sı bir Mac programı; yönetici parolası ister
  ve önce betiği gösterir. Bkz.
  [Belleği bir Mac üzerinde hazırlamak](mac-installer.md).

Hangi yolun işaretleneceğini makinenin ağı belirler: recovery macOS'u *o makinede*
indirir, dolayısıyla tek kartı Realtek Wi-Fi olan bir dizüstü yükleyiciyi açar ve
orada durur. Ethernet'i sürülüyorsa kablo kullanmanızı söyler.

Yalnızca çıkarılabilir diskleri listeler, bilgisayarın açıldığı diski asla; onun
hangisi olduğunu anlayamazsa hiçbirini listelemez. Mac'te, diskin kimliği
yazıldıktan sonra ve disk hâlâ listelenen diskse, seçilen yolun istediği düzende
siler. Windows ve Linux'ta hiçbir şey silmez: komutları verir.

![USB stick paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/usb.png#only-dark)
![USB stick paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/usb-light.png#only-light)

### Compatible Hardware

8 kategoride 738 aygıtı listeler — bu EFI'nin bir cevabı olanları — ada, kimliğe ya
da kext'e göre aranabilir, kategoriye, üreticiye ve destek durumuna göre
süzülebilir. Bir derlemenin okuduğu tabloların aynısından okunur, yani
derleyicinin yapacağı şeyden ayrı düşemez.

**Community** sekmesi öbür yarısıdır: buradan kimsenin yazmadığı sürücüler ve
eklentiler, her biri bir kart — projenin neyi kapsadığı ve kendisi hakkında ne
söylediği, sürümü ve lisansı, dosyayı kimin yüklediği, neye ihtiyaç duyduğu ve
neyle yan yana duramayacağı. *AI-written* ve *AI-assisted* neye dayandıklarıyla
birlikte gösterilir. **Report how it ran**, işlemciniz ve eşleşen aygıt kimlikleri
doldurulmuş bir issue açar; göndermeden önce okursunuz. Recommended, adı geçen
birinin çalıştırdığı demektir; kalanlar kendi ifadeleriyle deneyseldir ya da yalnızca izlenir.
Bkz. [Başkalarının yazdığı sürücüler](compatibility.md#başkalarının-yazdığı-sürücüler).

![Community sekmesi](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/community.png#only-dark)
![Community sekmesi](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/community-light.png#only-light)

![Compatible Hardware paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/hardware.png#only-dark)
![Compatible Hardware paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/hardware-light.png#only-light)

### Kexts

Programın içinde gelen 42 kext'i listeler: her birinin geldiği proje, sürümü,
lisansı ve kaç aygıt kimliği talep ettiği — birinin tuttuğu bir listeden değil,
kext'lerin kendilerinden okunarak. Ne işe yaradıklarına göre gruplanırlar; hiçbir
aygıtla eşleşmeyen bir kext, projesinin bir sözü varsa ne yaptığını onunla söyler.

![Kexts paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/kexts.png#only-dark)
![Kexts paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/kexts-light.png#only-light)

### About

Her cevabın nereden geldiğini söyler: hangi tabloyu hangi araç getirdi, türetildi
mi, ölçüldü mü, alıntılandı mı, bildirildi mi — ve hiçbir kaynağı olmayan
alanlar, tahmin edilmek yerine açıkça söylenir.

Programın kendini güncel tuttuğu yer de burası. Açılırken yayına bir kere, daha
yeni bir derleme olup olmadığını sorar — bir yayın paketleri yeniden derlenirken
numarasını korur, bu yüzden her birinin derlendiği commit'i karşılaştırır — ve
varsa kenar çubuğunda bir **Update available** düğmesi çıkar. **Install it**
sisteminizin paketini indirir, SHA-256'sı yayının listelediğiyle aynı değilse
reddeder, programı kapatır, yenisini yerine koyar ve yeniden açar; takas başarısız
olursa eskisi geri konur ve nedeni söylenir. Yalnızca
program değiştirilir: yanında yaptığınız EFI, rapor ya da recovery yerinde kalır.
Programı kendisi indirdiği için Windows ve macOS ona yeniden izin vermenizi
istemez. Açılıştaki kontrol oradan kapatılabilir; **Check now** istediğiniz an
sorar.

Mac'te program yaptıklarını uygulamanın içine değil, `Documents/Hackintosh EFI
Builder` klasörüne koyar; çünkü bir güncelleme uygulamayı bütünüyle değiştirir.

![About paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/about.png#only-dark)
![About paneli](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/about-light.png#only-light)

## Ne zaman internete bağlanır

EFI hazırlamak internet gerektirmez. Programın bağlantı açtığı anların hepsi
şunlar:

| Ne zaman | Nereye | Ne için |
|---|---|---|
| Açılışta | GitHub | Daha yeni bir derleme var mı. **About**'tan kapatılır |
| **Install it**'e basınca | GitHub | Güncelleme; SHA-256'sı listedekiyle aynı değilse reddedilir |
| Recovery indirince ya da güncel macOS'u sorunca | Apple | Yaklaşık 700 MB; liste |
| USB stick panelinde **No network** seçilince | Apple, GitHub | Yükleyici listesi, seçtiğiniz yükleyici, onu açan recovery ve UnPlugged |
| Bir topluluk sürücüsüne evet deyince | GitHub | Sürümü ve adımlarının indirdikleri, her biri kayıtlı SHA-256 ile |
| İçerideki derlemenin kapsamadığı bir macOS için Intel Wi-Fi ekleyince | GitHub | O macOS'un AirportItlwm derlemesi; SHA-256'sı kayıtlı olanla aynı değilse reddedilir |

Bunların hiçbiri makineniz hakkında bir şey göndermez. Bir projeyi açmak
tarayıcınızdan geçer, **Report how it ran** da öyle: o formun adresi açılırken
işlemcinizi ve eşleşen aygıt kimliklerini GitHub'a taşır; göndermeden önce
okursunuz.
