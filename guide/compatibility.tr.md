---
title: Uyumluluğu kontrol edin
---

# Uyumluluğu kontrol edin

**Compatible Hardware** paneli 8 kategoride 738 aygıtı listeler — bu deponun
bildiği her şeyi — ada, kimliğe ya da kext'e göre aranabilir şekilde. **Machine**
paneli aynı soruyu, başında oturduğunuz bilgisayar için yanıtlar.

İkisinin de kapsamadığı donanım için, bir şey satın almadan önce okumaya değer
kılavuzlar bunlar.

- [Anti-Hackintosh Buyers Guide](https://dortania.github.io/Anti-Hackintosh-Buyers-Guide/)
- [İşlemciler](https://dortania.github.io/Anti-Hackintosh-Buyers-Guide/CPU.html#cpus-to-avoid)
- [Ekran kartları](https://dortania.github.io/GPU-Buyers-Guide/)
- [Anakartlar](https://dortania.github.io/Anti-Hackintosh-Buyers-Guide/Motherboard.html)
- [Depolama](https://dortania.github.io/Anti-Hackintosh-Buyers-Guide/Storage.html)
- [Wi-Fi kartları](https://dortania.github.io/Wireless-Buyers-Guide/unsupported.html)

## Hiçbir kılavuzun söylemediği şeyler

Bir nesil desteklenirken içindeki tek bir parça desteklenmiyor olabilir. Bunlar
`data/field.toml` içinde, gözlemleyen kişinin adıyla birlikte kayıtlıdır.
Derleyici ilkini bildirir; ikincisi için söylediği, kext'in kendi listesidir:

!!! note "Intel Core i5-10200H"
    macOS kuruluyor, ama tümleşik grafik hiçbir zaman hızlanmıyor. Comet Lake
    nesil olarak destekli, dolayısıyla yalnızca nesil kuralına bakan bir sistem
    buna "destekli" derdi.

    *Gözlemleyen: yusufklncc.*

!!! note "Broadcom Wi-Fi, macOS 14'ten itibaren"
    `AirportBrcmFixup` Apple'ın kendi Broadcom sürücüsünün yerini almaz, onu
    yamalar — ve Apple o sürücüleri teker teker kaldırdı, dolayısıyla kartların
    hepsi aynı yerde bitmiyor. Kextin README'si her macOS için hangi sürücünün
    hangi kimlikleri talep ettiğini sayıyor:

    | Kart | Nereye kadar sürülüyor |
    |---|---|
    | `43a0`, `43a3`, `43ba` | **Ventura** — sonra *"[14+] Use with OCLP"*, `AirPortBrcmNIC: removed` |
    | `4331`, `4353` | **Catalina** — `[11]`'de `AirPortBrcm4360: removed` |
    | `432b` | **Mojave** — `[10.15]`'te `AirPortBrcm4331: removed` |

    Kendi tavanının üstünde bir kart, kurulu sisteme uygulanan OpenCore Legacy
    Patcher root patch'lerine ihtiyaç duyar; bir EFI'nin enjekte ettiği hiçbir
    şey bunu yapamaz.

    Kext başka Broadcom kimliklerini de eşliyor ve o tablo onları hiç anmıyor.
    Onlar için builder bir aralık uydurmak yerine bunu açıkça söylüyor.

    Tavanın üstünde bir macOS istediğinizde builder bunu söylüyor; hiç
    yüklenmeyecek bir kexti sessizce eklemiyor.

    *Dell Wireless 1820A üzerinde yusufklncc'nin gözlemi: Sequoia recovery'de
    eski sürücüler elle enjekte edilince Wi-Fi ikonu çıkıyor, bağlı olduğunu
    bildiriyor ve hiçbir ağ listelemiyor. Recovery'de root patch'lerin hiçbiri
    olmadığı için bu beklenen davranış.*

Realtek tabanlı Wi-Fi kartlarının bu EFI'de sürücüsü yok. Yenileri için topluluk
sürücüleri var (aşağıda), ama deneysel; kurulumun kendisi için yine Ethernet
kablosu yolun etrafından dolaşmanın yoludur — bkz.
[USB belleği hazırlayın](usb.md).

## Başkalarının yazdığı sürücüler

r/hackintosh'ta neredeyse her hafta yeni sürücüler ve eklentiler çıkıyor:
Realtek Wi-Fi (AirPort_RTW89, RTLAirLink), Realtek ve Intel Bluetooth'ta AirDrop ve
Handoff (BroadTek), RX 9070 grafik (AMDRadeonRDNA4), Intel Xe3 grafik
(MeowXE3), Intel Arc, NVIDIA Turing ve sonrası, hibrit Intel işlemciler için
P-çekirdek ayarları.

Program bunları tek bir kayıtta tutar: `data/community.toml`. Her biri için
projenin kendisi hakkında söylediğini kendi kelimeleriyle, sürümünü ve kext'inin
bildirdiği aygıt kimliklerini kaydeder — elle yazılmış değil, kext'ten okunmuş.
Makinenizde bunlardan birinin sürdüğü, bu EFI'de ise hiçbir şeyin sürmediği bir aygıt varsa, Machine paneli bunu
kehribar renkte, Apple'ın cevabının yanında ve asla onun yerine söyler;
Compatible Hardware da onları **Community** sekmesinde, her proje için bir kartla listeler.

Siz seçmedikçe hiçbiri EFI'nize girmez ve makinenizin macOS aralığı hiçbirine
dayanmaz. Makineniz adımları burada kayıtlı olan birine, onun söylediği macOS için
uyuyorsa, **EFI** paneli derleme bitince onu önerir; sizin yerinize hiçbir şey
seçilmez. Evet derseniz projenin kendi
sürümü GitHub'dan indirilir, kaydedilen dosyayla bayt bayt aynı değilse
reddedilir, ve projenin kendi elle kurulum adımları her biri alıntılanarak
uygulanır: AirPort_RTW89 için bu, OpenCore Legacy Patcher'dan eski Wi-Fi yığını,
bir `Kernel -> Block` girdisi, `Disabled` yapılan `SecureBootModel` ve Tahoe'da
`-amfipassbeta` demektir. Sonuç `ocvalidate` ile kontrol edilir. Kalanlar
eklenmez, bağlantısı verilir: README'si yalnızca kendi yükleyicisini çalıştırmanızı
söyleyenler — RTLAirLink, MeowXE3 — ve adımları burada kayıtlı olmayanlar.

Bu projelerin çoğu yapay zekâ kodlama araçlarıyla yazılıyor ve her kart bunu,
gösterilebildiği yerde, neye dayandığıyla birlikte söyler:

- **AI-written** — proje kodunun bir yapay zekâyla yazıldığını söylüyor, ya da son
  commit'lerinin en az yarısı birini ortak yazar olarak anıyor.
- **AI-assisted** — bazı commit'ler birini anıyor, ya da depoda yalnızca bir
  yapay zekâ kodlama aracına talimat vermek için var olan dosyalar duruyor
  (`CLAUDE.md`, `AGENTS.md`...).
- **Etiket yok** — hiçbir şey ne biri ne öteki diyor. Bu, elle yazıldığı anlamına
  gelmez.

Etiket bir projenin nasıl yapıldığıyla ilgili, çalışıp çalışmadığıyla değil:
deneysel olan her iki durumda da deneyseldir. EFI bölmesi birini eklemek
isteyip istemediğinizi sorarken de aynı etiket gösterilir.

Her kart, sürüm dosyasını GitHub'a kimin koyduğunu da söyler: bir GitHub Actions
iş akışı ya da dosyanın gönderildiği hesap. GitHub'ın tam o dosya için bir derleme
onayı (attestation) tuttuğu yerde — dosyanın adı belli bir iş akışı çalışmasından
çıktığına dair imzalı beyanı — kart bunu da söyler. İndirileni kaynağa bağlayan
yalnızca bu onaydır; diğer ikisi dosyanın nereden geldiğini söyler, içinde ne
olduğunu değil.

### Geri çıkarmak

Topluluk sürücüsü eklenmiş bir EFI, `OC` klasöründe iki şey daha tutar:

- `config-without-community.plist` — config'in, hiçbiri eklenmeden önce
  derlendiği hâli. Bu program olmadan geri dönmek için `config.plist`'in adını
  başka bir şey, bu dosyanınkini `config.plist` yapın. Ekledikleri kext'ler
  `Kexts` içinde kalabilir: OpenCore config'inde yazmayan hiçbir şeyi yüklemez.
- `Community/record.json` — hangi sürücüler, hangi sürüm, her indirmenin
  SHA-256'sı. Bir sürücü derlemenin kendi kext'lerinden birinin yerini aldıysa
  asıl kext `Community/replaced` içinde saklanır ve oradaki `README.txt` onunla
  ne yapılacağını söyler.

Derleme bitince **EFI** bölmesi bunları listeler; her birinin yanında **Take
out** vardır. O sürücünün değiştirdiği her şeyi geri koyar, diğerlerini olduğu
gibi bırakır.

### Nasıl çalıştığını bildirmek

Karttaki **Report how it ran**, bu depoda bir GitHub issue'su açar: sürücü,
sürümü, işlemciniz ve makinenizde eşleştiği aygıt kimlikleri doldurulmuş olarak
gelir — makine hakkında başka hiçbir şey değil — ve çalışıp çalışmadığını, hangi
macOS'ta denendiğini sorar. Göndermeden önce okursunuz. Haftalık inceleme
issue'su bu raporları sürücü sürücü tablolar; bir sürücü experimental'dan
recommended'a bunlara bakılarak geçer.

Depo her hafta her projenin yeni sürümünü kontrol eder ve henüz kayıtlı
olmayan yeni projeleri bir kişinin bakması için listeler; kayda makine tarafından
hiçbir şey eklenmez.
