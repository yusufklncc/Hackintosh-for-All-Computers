---
title: USB belleği hazırlayın
---

# USB belleği hazırlayın

Belleğin iki şeye ihtiyacı var: az önce derlediğiniz `EFI` klasörü ve macOS'un
kendisi. **USB stick** paneli ikincisi için üç yol sunar, üçü de Apple'dan.

| | macOS nereden gelir | Bedeli |
|---|---|---|
| **Recovery** | Program Apple'dan indirir | Yaklaşık 700 MB. Açılır, bağlanır ve macOS'un kalanını kurulum yapılan makinede indirir. macOS'un zaten sürdüğü bir ağ kartı ister. Herhangi bir 2 GB bellek yeter. |
| **No network** | Program Apple'ın bütün yükleyicisini indirir | 6-19 GB, High Sierra ve sonrası. Hiç ağ olmadan kurar. Sequoia ve Tahoe için 32 GB, diğerleri için 16 GB bellek. Bkz. [İnternet gerektirmeyen bellek](offline.md). |
| **Installer image** | Elinizdeki bir *Install macOS* uygulaması | Yalnızca Mac'te. Bkz. [Belleği bir Mac üzerinde hazırlamak](mac-installer.md). |

Recovery daha kısa yol. **No network** ise makinenin kurulum sırasında macOS'un
kullanabileceği bir ağı yoksa, ya da bağlantı güvenilmeyecek kadar yavaşsa
devreye giren cevap.

## Recovery ile — hepsini program yapar

1. **USB stick** panelini açın. İlk adım üç yol sunar; **Recovery**'yi seçin.
   Kurulum yapılacak makinede macOS'un sürdüğü bir ağ kartı varsa *for this
   machine* diye işaretlidir.

2. macOS'u seçin. Her karo, OpenCore'un getirdiği kart tablosunun Apple'dan
   isteyebildiği bir sürüm; en yenisi başta.

3. Belleği seçin. Gördüğü çıkarılabilir diskleri listeler ve her biri için,
   olduğu gibi hazır mı — GPT altında yeterli yeri olan FAT32 — yoksa önce
   silinmesi mi gerekiyor, söyler. Mac'te orada silin: diskin kimliğini yazmanızı
   ister. Windows ve Linux'ta panel, yönetici olarak çalıştıracağınız komutları verir.

4. **Put it on the stick** düğmesine basın. Recovery doğrudan belleğe iner, EFI
   de yanına kopyalanır:

```
/Volumes/USB/
├── EFI/                       derleyicinin yazdığı klasör
└── com.apple.recovery.boot/   BaseSystem.dmg + BaseSystem.chunklist
```

Belleğin tamamı bu. `EFI` içine zaten orada olmayan hiçbir şey girmez, recovery
klasörü de onun içinde değildir — OpenCore o adı kendi yanında arar.

USB'den açıp OpenCore seçicisinde recovery satırını seçin. Adı belleğin adı ve
ardından *(dmg)* olur — `USB (dmg)` — ya da *macOS Base System*. Onu seçin; yükleyici macOS'un kalanını kendisi indirir.

!!! warning "İndirme, kurulum yapılan makinede olur"
    Belleği hazırlayan makinede değil. O makinenin kurulum sırasında Ethernet'e,
    ya da macOS'un zaten sürdüğü bir Wi-Fi kartına ihtiyacı var.

    **USB stick paneli hangisi olduğunuzu söylüyor**, ikinci adımında;
    Machine panelinin gösterdiği makineden — bu makine ya da orada açtığınız
    rapor — okuyarak:

    | Ne diyor | Ne demek |
    |---|---|
    | *This machine can download during the install* | Wi-Fi'nin macOS sürücüsü var. Yapılacak başka bir şey yok. |
    | *Use an Ethernet cable for the install* | Wi-Fi'nizin macOS sürücüsü yok ama Ethernet'inizin var. Recovery çalışır — başlamadan önce kablo takın. Realtek Wi-Fi'lı dizüstülerde en sık görülen durum bu. |
    | *Recovery cannot finish on this machine* | Buradaki hiçbir sürücü iki kartı da almıyor, ya da kart bulunamadı. Panel bunun yerine **No network** yolunu işaretler — bkz. [İnternet gerektirmeyen bellek](offline.md) — ya da desteklenen bir kart takın. |
    | *Not known for this machine* | Okunacak rapor yok, ya da içinde aygıt yok. Tahmin etmez. |

Artık USB'den açabilirsiniz.

!!! danger "Apple hesabınıza girmeden önce"
    Program her derlemeye kendi seri numarasını, MLB'sini ve UUID'sini verir; ama
    `ROM` bir yer tutucudur (`11:22:33:44:55:66`), çünkü sizin kendi makinenizin
    MAC adresi olmak zorundadır. Hazır indirilen bir config ise dördünü de onu
    indiren herkesle paylaşır.

    iCloud, iMessage veya FaceTime'a girmeden önce
    [Yükleme sonrası](post-installation.md) adımlarıyla kendinizinkini üretin.

!!! tip "Elinizde bir Mac varsa ve hedef legacy BIOS bir makineyse"
    **Installer image**: tam offline yükleyiciyi, EFI'yi ve legacy açılışı
    tek bellekte, sonradan tekrar klonlayabileceğiniz bir disk imajı içinde
    kurmak. Bkz. [Belleği bir Mac üzerinde hazırlamak](mac-installer.md).

[BIOS ayarlarını yapın :material-arrow-right:](bios.md){ .md-button .md-button--primary }
