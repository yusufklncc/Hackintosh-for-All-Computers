---
title: Bu nedir
template: home.html
hide:
  - navigation
  - toc
home:
  prefix: "tr/"
  pill: "En yeni sürüm"
  title: "macOS,<br><em>elinizdeki bilgisayarda.</em>"
  lede: "Tek bir program makinenizi okur, macOS'un her parçayla ne yapabildiğini söyler, gereken OpenCore EFI klasörünü yazar ve macOS'la birlikte USB belleğe koyar."
  get: "İndir"
  get_for: "{os} için indir"
  read: "Rehberi oku"
  meta: "Windows, macOS, Linux · Yosemite'den Tahoe'ya · MIT"
  note: "macOS'un çalışıp çalışmayacağı donanıma bağlı. Program bildiğini söyler, bilmediğine de unknown der."
  alt_machine: "Machine paneli: bir dizüstünün her parçası, macOS'un onu sürüp sürmediği, en eski ve en yeni macOS'u belirleyen parçalar"
  stat_devices: "tablolarındaki aygıt"
  stat_kexts: "içinde gelen kext"
  stat_configs: "denetlenmiş OpenCore config'i"
  stat_community: "izlenen topluluk projesi"
  steps_title: "Üç adım, <em>sırasıyla.</em>"
  steps_lede: "Her panel bir sonrakine götürür, biten adım kenar çubuğunda işaretlenir."
  steps:
    - title: "Makineyi okuyun"
      text: "Her parça, onu süren kext, çalıştırabildiği macOS sürümleri ve her iki ucu belirleyen parça. Başka bir bilgisayar için mi hazırlıyorsunuz? Orada bir rapor kaydedip burada açın; içinde seri numarası yoktur."
      link: "another-machine/"
      more: "Başka bir makine için kurmak"
      shot: machine
      near: true
      alt: "Machine paneli"
    - title: "EFI'sini hazırlayın"
      text: "Her seferinde tek soru. Algılanan cevap işaretlidir, seçim yine sizindir; bir cevaba tıklayınca o soruya dönersiniz. Sonunda yazılanlar klasörden geri okunup gösterilir, elle yapılacaklar da yanında."
      link: "efi/"
      more: "Her soru ve nedeni"
      shot: built
      alt: "Derleme bitince EFI paneli: kimlik, kext'ler, ses layout'u ve elle yapılacaklar"
    - title: "Belleği hazırlayın"
      text: "macOS'un belleğe nasıl geleceği, hangi macOS, hangi bellek. Makinenin çalıştırabildiğinin ötesindeki sürüm, onu durduran parçayla birlikte işaretlenir; yine de seçebilirsiniz."
      link: "usb/"
      more: "USB belleği hazırlayın"
      shot: usb
      alt: "USB stick paneli: macOS sürümleri, bu makinenin ötesindekiler işaretli"
  does_title: "Değişmek üzere olan makine <em>için yapıldı.</em>"
  does:
    - title: "Hazırlamak için internet gerekmez"
      text: "Tablolar, kext'ler ve OpenCore programın içinde. .NET yok, Python yok, yanına kurulacak bir şey yok."
    - title: "Kurmak için de gerekmeyebilir"
      text: "macOS'un ağ sürücüsü olmayan makineler için Apple'ın bütün yükleyicisi, parça parça doğrulanarak belleğe konur. Recovery'de yazılacak tek satır vardır."
      link: "offline/"
      more: "İnternet gerektirmeyen bellek"
    - title: "Apple'ın dosyaları Apple'dan"
      text: "Recovery ve yükleyiciler siz isteyince, kendi bilgisayarınızda Apple'dan indirilir. Burada Apple'a ait hiçbir şey dağıtılmaz."
    - title: "Yazdığını denetler"
      text: "Hazırladığı her EFI OpenCore'un kendi ocvalidate aracıyla denetlenir, yayımlanan her config de kayıtlı bir özete bağlıdır; bir değişiklik, başkalarının indirdiğini fark edilmeden değiştiremez."
    - title: "Kendini güncel tutar"
      text: "Açılışta bir kez yeni derleme olup olmadığını sorar, About'tan kapatılır. Install'a basınca, yalnızca SHA-256'sı listedekiyle aynıysa kurar."
    - title: "Terminalden de çalışır"
      text: "Pencere, terminaldeki programın aynısını çalıştırıp cevaplarını çizer. Buradaki her şey penceresiz de yapılabilir."
      link: "terminal/"
      more: "Pencere olmadan"
  says_title: "Bildiğini söyler, <em>bilmediğini de.</em>"
  says_lede: "Machine panelindeki sözcükler ve her birinin anlamı."
  says:
    - badge: "supported"
      tone: ok
      text: "Buradaki bir tablo bu aygıtı adıyla tanıyor ve macOS'ta sürücüsü var ya da ekleniyor. Takılı olduğu her makine için bir söz değil."
    - badge: "third-party driver"
      tone: warn
      text: "Apple'ın sürücüsü yok, bir topluluk projesi üstleniyor. Aşaması ve bu kartta çalıştırılıp çalıştırılmadığı yanında yazar."
    - badge: "not supported"
      tone: bad
      text: "Bir kaynak macOS'un bunu sürmediğini söylüyor. Yuvaya takılı bir kartsa çözüm genellikle değiştirmektir."
    - badge: "unknown"
      tone: none
      text: "Buradaki hiçbir şey bunun hakkında bir şey söylemiyor. Çalışmadığı anlamına gelmez."
  sources: "Cevapların kaynağı, alan alan: {derived} türetilmiş, {measured} ölçülmüş, {quoted} alıntı, {reported} çalıştıran birinin bildirdiği, {none} kaynağı olmayan ve bunu açıkça söyleyen. About paneli hepsini listeler."
  community_title: "Başkalarının <em>yazdığı sürücüler.</em>"
  community_text: "{n} topluluk projesi: Realtek Wi-Fi, Intel Xe ve Arc, yeni NVIDIA ve AMD kartlar, 2.5G Ethernet. Hepsi kendi sözleriyle; sürümü, lisansı, dosyayı kimin yüklediği ve gösterilebildiği yerde yapay zekâyla yazılıp yazılmadığıyla birlikte. Siz evet demedikçe hiçbiri EFI'ye girmez, giren de geri çıkarılabilir."
  community_link: "compatibility/#başkalarının-yazdığı-sürücüler"
  community_more: "Nasıl seçiliyorlar"
  alt_community: "Community sekmesi: proje başına bir kart, aşaması ve kendi sözleriyle"
  download_title: "İndirin"
  download_lede: "Tek paket, içinde iki program: ikisini bir arada tutun."
  downloads:
    - title: "Windows"
      text: "İstediğiniz yere çıkarın, HackintoshEFIBuilder.exe'yi çalıştırın."
      file: HackintoshEFIBuilder-win-x64.zip
    - title: "macOS, Apple silicon"
      text: "Çıkarın, uygulamayı Uygulamalar'a sürükleyin, açın."
      file: HackintoshEFIBuilder-osx-arm64.zip
    - title: "macOS, Intel"
      text: "Çıkarın, uygulamayı Uygulamalar'a sürükleyin, açın."
      file: HackintoshEFIBuilder-osx-x64.zip
    - title: "Linux"
      text: "chmod +x verin ve çalıştırın."
      file: HackintoshEFIBuilder-linux-x64.AppImage
  blocked: "Programlar imzalı değil; Windows ve macOS ilk çalıştırmayı reddeder."
  blocked_more: "Tek ayarla izin verilir"
  online: "Nereye, ne zaman bağlandığı:"
  online_link: "app/#ne-zaman-internete-bağlanır"
  online_more: "listenin tamamı"
---

## Kısa yol

1. [Programı indirin](app.md) ve çalıştırın. Sisteminiz açmayı reddederse
   [bu beklenen bir şey ve tek ayarla çözülüyor](blocked.md).
2. [Builder'ın sorularını yanıtlayın](efi.md). Bir `EFI` klasörü yazar.
3. [USB belleği hazırlayın](usb.md) — program Apple'ın recovery sürümünü indirir ve
   ikisini de kopyalar; Mac'te belleği biçimlendirir de.
4. [BIOS'u ayarlayın](bios.md), bellekten açın ve
   [macOS'u kurun](installation.md).
5. Apple hesabınıza girmeden önce
   [kendi ROM ve seri numaranızı ayarlayın](post-installation.md).

Yukarıdakilerin hepsi terminalden de, ya da iki zip dosyasından elle de
yapılabilir. Hepsi tek sayfada: [Pencere olmadan](terminal.md). Terminalden
çıkan EFI klasörü birebir aynıdır.

## Yapmayacağı şeyler

**Tahmin etmez.** Makine bir şeyi söyleyebiliyorsa seçenek *detected* diye
işaretlenir, seçimi yine siz yaparsınız — tespit yanılabilir. Yalnızca bir
uzmanın değiştireceği bir soru, framebuffer kimliği, algılanan cevabı kendiliğinden
alır; böyle işaretli olarak ekranda kalır, tek tıkla değiştirilir, **Advanced** da
onu diğerleri gibi sorar.

**Veri sahibi olmadığı donanımı biliyormuş gibi yapmaz.** Bir aygıtın yanındaki
`unknown`, buradaki hiçbir tablonun o aygıt hakkında bir şey söylemediği
anlamına gelir; çalışmayacağı anlamına değil.

**Apple'ın yazılımını yeniden dağıtmaz.** Ne yükleyici, ne BaseSystem, ne imaj:
recovery indirmesi Apple'dan, Apple'ın kendi protokolüyle, OpenCore'un bunun
için verdiği araçla yapılır. USB stick panelindeki macOS sürüm simgeleri Apple'a
aittir ve bir karonun hangi sürüm olduğunu göstermek için oradadır.

!!! question "Bir şey ters gittiyse"
    Elinizde ne olduğunu ve ne olduğunu yazarak issue açın. Machine panelindeki
    **Save this machine's report** içinde seri numarası bulunmayan bir
    `machine.json` yazar; onu eklemek
    tahmini cevaba çevirir.
