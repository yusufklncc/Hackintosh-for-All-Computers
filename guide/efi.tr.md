---
title: EFI'nizi alın
---

# EFI'nizi alın

**EFI** panelini açın ve başlata basın. Birkaç soru sorar ve klasörü yazar.

Cevabı makinenizden okuyabildiği yerde onu *detected* diye işaretler, devam
etmek yine sizdedir — tespit yanılabilir. Pencerede bir soru istisnadır; onu
yalnızca bir uzman değiştirir: **Which framebuffer id?**. **Advanced** işaretli
değilse algılanan cevabı alır. Terminal hepsini sorar.

Her cevap sorunun üstünde numaralı bir etiket olarak kalır, bu soru *detected*
diye işaretlidir. Birine ya da **Back**'e tıklayınca o soruya dönersiniz;
öncesindeki cevaplar sizin yerinize yeniden verilir. Motorun bu sırada
yazdıkları **Show details** altındadır.

Bitince panel yazılanı klasörden geri okuyup gösterir — hangi Mac olarak
göründüğü, kext'ler, ses layout'u, SecureBootModel — ve `NEXT-STEPS.txt`'nin
elle yapılmak üzere bıraktıklarını. Evet dediğiniz bir topluluk sürücüsü orada
**Take out** ile listelenir; bkz. [Geri çıkarmak](compatibility.md#geri-çıkarmak).

## Donanımınızın macOS için anlamı

Önce ne bulduğunu söyler:

```
Hardware for macOS  from this machine

  CPU          Intel(R) Core(TM) i5-4200U CPU @ 1.60GHz  supported     haswell, laptop profile
  Graphics     Intel(R) HD Graphics Family  [8086:0a16]  supported     Intel iGPU, haswell
  Audio        Realtek ALC283                            supported     AppleALC, 11 layouts to try
  Ethernet     Intel Ethernet                            supported     IntelMausi.kext  [8086:1559]
  Wi-Fi        Intel Wi-Fi                               supported     AirportItlwm.kext  [8086:08b3]
  Bluetooth    Intel Bluetooth                           supported     IntelBluetoothFirmware.kext
  Storage      no NVMe                                   -             nothing to add
  Trackpad     Alps Pointing-device                      supported     on PS/2
  Camera       TOSHIBA Web Camera - FHD                  supported     USB, so the class driver handles it

  Nothing here is known to be unsupported.
```

`unknown`, buradaki hiçbir tablonun o parça hakkında söyleyecek bir şeyi olmadığı
anlamına gelir; çalışmayacağı anlamına değil. Bu ekrandaki hiçbir şey derlemeyi
durdurmaz — bir kart desteklenmiyorsa bunu söyler ve değiştirmeyi önerir, karar
sizde kalır.

**Machine** paneli aynı okumayı, derleme başlatmadan, istediğiniz an gösterir.

## Sorular

```
[1] Which machine is this EFI for?
      detected: This machine
       1) This machine <- detected
       2) Another machine, and I have its hardware report
       3) Another machine, and I do not have one
       4) Neither - just write this machine's report, to build for it elsewhere
      > 1

[2] Use what was detected, or answer for yourself?
       1) Use it
       2) Answer for myself
      > 2

[3] What kind of machine is this?
      detected: Laptop
       1) Desktop
       2) Laptop <- detected
      > 2

[4/6] Which CPU generation?
      detected: Kaby Lake
      ...
      10) Kaby Lake <- detected
      > 10

[5/6] Board or laptop brand?
      detected: HP
       3) HP <- detected
      > 3

[6/6] Which macOS are you installing?
      ...
```

**Use it** cevabı sonraki üçünü atlar. **Birinci** soru önemli, çünkü USB bellek genellikle zaten çalışan bir
bilgisayarda hazırlanır; kurulum yapılacak makinede değil. Bkz.
[Başka bir makine için kurmak](another-machine.md).

### Hangi macOS, ve bunun neden yalnızca kext meselesi olmadığı

Bir config bir Mac kimliği iddia eder ve macOS neyi kuracağına donanımınıza değil,
o kimliğe bakarak karar verir.

!!! example "Bunun önlediği hata"
    `MacBookPro14,1` iddia eden bir config'de Tahoe isteyin, kurulum sebebini
    söylemeden durur — çünkü Apple o modele Ventura'ya kadar hizmet veriyor.

Derleyici bunu siz oraya varmadan denetler. Profilinizdeki kimlik istediğiniz
sürüme hizmet verilenlerden değilse, verilenleri adlarıyla sayar ve birini
ayarlamayı teklif eder — önce aynı aileden, ve asla halihazırda kullanılan
kimliği değil. Reddederseniz istediğiniz şeyi derler ve ne olacağını söyler.

## Yol boyunca teklif ettikleri

Bunların hiçbiri, cevaplarınız onu ilgili hale getirmedikçe sorulmaz; ve her biri
reddedilebilir.

<div class="grid cards" markdown>

-   **SSDT'ler**

    SSDTTime, makinenin kendi ACPI tablolarından sormadan çıkarabildiklerini
    çıkarır, her birinin sonucunu söyler, kalanı için menülerini açıp açmayacağını
    sorar. Dizüstünün gerçek denetleyicisine (EC) dokunulmaz.

-   **USB portları**

    Windows'ta, ve yalnızca EFI o makine içinse: portları orada eşlemek, genel
    olanı yerine macOS'un ihtiyaç duyduğu port haritasını üretir. Başka her yerde,
    elinizdeki harita `--usb-map` ile verilir.

-   **Framebuffer ve device-id**

    Intel grafiklerde yongaya uygun framebuffer kimliğini teklif eder. Yonga
    WhateverGreen'in olduğu gibi listelediklerinden değilse, sahte bir device-id
    isteyip istemediğinizi cümleyi alıntılayarak sorar; cümle yoksa neyin
    çalıştığını bildireni adıyla anar.

-   **Trackpad**

    SMBus bir trackpad ayrıca sorulur, çünkü PS/2 ile SMBus farklı kext'ler
    ister. I²C, aşağıdaki ağ kartları sorusuyla birlikte gelir.

</div>

## Ağ kartları ve yanındakiler

Makinedeki ağ kartları, NVMe diskin kext'i ve I²C trackpad'inki, tek soruda:

```
  Ethernet
      8086:15b8  needs IntelMausi.kext        Intel Ethernet, v1.0.8
  Wi-Fi
      8086:2723  needs AirportItlwm.kext      Intel Wi-Fi, v2.3.0

Add these to the EFI?
   1) Yes, for every macOS version they support
   2) Yes, for one macOS version only
   3) No, leave them out
```

**Her sürüm için** seçeneği, her kext'i geçerli olduğu macOS aralığıyla birlikte
koyar ve doğru olanı yüklemeyi OpenCore'a bırakır; böylece tek EFI hepsini açar.
**Tek sürüm** seçeneği yalnızca o sürümün ihtiyacı olanı koyar.

Intel Wi-Fi istisnadır: her macOS için ayrı derlenir, bu yüzden söylediğiniz sürüm
için konur. **No**, sorunun kapsadığı her şeyi dışarıda bırakır; NVMe ve trackpad
kext'lerini de.

---

Sonra `EFI` klasörünü yazar. Orada duran bir EFI, yanında `EFI-previous` olarak
saklanır; içinde başka bir şey olan klasör — başka bir sistemin açılış dosyaları,
sizin dosyalarınız — reddedilir ve ona dokunulmaz. Makineye uyan topluluk sürücüleri
en sonda tek tek sorulur; pencere klasörü açmayı teklif eder.

[USB belleği hazırlayın :material-arrow-right:](usb.md){ .md-button .md-button--primary }
