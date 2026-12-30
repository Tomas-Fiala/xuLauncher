# xuLauncher

[English](README.md) · **Čeština**

Nativní spodní dock pro Xubuntu a další prostředí s kompatibilním správcem oken v relaci X11. Dock se zobrazuje uprostřed spodní hrany každého monitoru.

## Instalace balíčku na Xubuntu

Stáhněte [balíček `.deb` ze stránky vydání](https://github.com/Tomas-Fiala/xuLauncher/releases). V adresáři se staženým balíčkem spusťte příkaz s odpovídající verzí:

```bash
sudo apt install ./xulauncher_0.4.0~beta6_all.deb
```

V grafické relaci X11 potom otevřete **xuLauncher** z nabídky aplikací nebo spusťte `xulauncher` v terminálu.

Balíček lze sestavit ze zdrojového kódu příkazem `sh packaging/build-deb.sh`. Výsledek se uloží do `dist/`.

## Spuštění ze zdrojového kódu

V grafické relaci X11 otevřete terminál ve složce projektu:

```bash
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-wnck-3.0 gir1.2-keybinder-3.0 python3-xcffib python3-cairo
/usr/bin/python3 -m xulauncher
```

## Ovládání

Výchozím jazykem je angličtina. V nabídce **Settings → Appearance → Language** můžete přepnout na **Češtinu** nebo **Deutsch**. Dock změnu použije hned a zapamatuje si ji pro příští spuštění.

- **Pravé kliknutí na hodiny** otevře nabídku pro připnutí aplikace nebo otevření nastavení. Při vypnutých hodinách je na jejich místě tlačítko nabídky.
- **Kliknutí na hodiny** otevře kalendář s aktuálním měsícem. Šipky v kalendáři umožní procházet další měsíce.
- **Kliknutí na ikonu** spustí aplikaci nebo aktivuje její okno. Kliknutí na ikonu jediného aktivního okna ho minimalizuje. Pokud má aplikace více oken, najetí nebo kliknutí na ikonu otevře výběr. Výběr viditelného okna ho minimalizuje. Minimalizované nebo zakryté okno se zobrazí. Aktivní ikona je větší a počet teček ukazuje počet oken. Nepřipnuté spuštěné aplikace se zobrazují vpravo.
- **Přetažením připnuté ikony** ji přesunete před nebo za jinou připnutou ikonu. Nové pořadí se uloží a promítne se do výchozích číselných zkratek.
- **Pravé kliknutí na ikonu aplikace** otevře výběr konkrétního okna a akce pro připnutí, odebrání nebo změnu pořadí ikony.
- **Super+1 až Super+9** otevřou prvních devět připnutých aplikací. **Super+0** otevře desátou. Má-li aplikace více oken, držte **Super** a opakovaným stiskem stejného čísla mezi nimi přepínejte. Puštěním **Super** potvrdíte výběr. Viditelné okno se minimalizuje, skryté se zobrazí. **Esc** výběr zavře. U jediného okna jej zkratka střídavě aktivuje a minimalizuje. V kartě **Klávesové zkratky** lze nastavit vlastní kombinaci pro libovolnou připnutou aplikaci, například `<Control><Alt>u`. Prázdné pole zkratku aplikace vypne a tlačítko **Výchozí** obnoví zkratku podle pořadí.
- **Lupa** otevře vyhledávání po najetí nebo kliknutí. **Super+B** nebo náhradní **Ctrl+Alt+B** nejdřív zobrazí skrytý dock a pak otevře stejnou nabídku u lupy. Pište název aplikace, šipkami můžete vybrat z našeptaných výsledků a **Enter** aplikaci spustí. Hledání funguje i bez diakritiky a zahrnuje nepřipnuté aplikace.
- **Super+V** nebo náhradní **Ctrl+Alt+V** otevře celoplošný přehled otevřených i minimalizovaných oken ze všech pracovních ploch. Náhledy mají různou velikost a při nezměněném rozmístění oken zůstávají na stejném místě. Okno vyberete kliknutím nebo šipkami a klávesou **Enter**. Přehled zavřete klávesou **Esc**.
- **Super+M** nebo náhradní **Ctrl+Alt+M** minimalizuje aktivní okno.
- **Nastavení → Vzhled → Pozadí docku** nabízí klasické pozadí nebo sklo na šířku docku či celého monitoru. Sklo rozostří pás plochy pod dockem pomocí XComposite. Pokud vrstva plochy není dostupná, použije se průsvitné podbarvení. Změna tapety se může projevit až za 15 sekund.
- **Více monitorů.** Dock reaguje na připojení, odpojení i otočení monitoru. Připnuté aplikace a nastavení jsou společné. Pokud žádný dock není aktivní, zkratky pro hledání a přehled oken použijí obrazovku pod ukazatelem myši. V režimu trvale viditelného docku počítá xuGrid zóny ze zbývající plochy každého monitoru.
- Výchozí volba **Nastavení → Vzhled → Vždy zobrazovat malý dock** vyhradí spodní pruh každého monitoru. Maximalizovaná okna končí nad dockem. Běžná okna se po přetažení nebo změně velikosti vrátí nad dock. Pokud se nevejdou, zmenší se jejich výška. Zvětší se jen ikona aktivní aplikace, i když přes dock přejedete myší. **Super+mezerník** přepíná fokus mezi dockem a aplikací, **Esc** vrací fokus aplikaci.
- Po vypnutí této volby se obnoví automatické skrývání. Při překryvu s viditelným oknem na aktuální ploše se dock skryje. Dočasně ho zobrazíte krátkým podržením myši uprostřed spodní hrany. Při aktivní aplikaci přes celou obrazovku (včetně bezrámečkového režimu) se zobrazení myší automaticky pozastaví. Pro hry v okně lze v nastavení vzhledu vypnout volbu **Zobrazovat na spodní hraně**.
- V režimu automatického skrývání **Super+mezerník** skryje nebo zobrazí dock i přes jiné okno. Při překryvu se dock po ztrátě fokusu znovu skryje, když je ukazatel mimo něj. Zkratku lze změnit v nastavení. Zobrazený dock s fokusem lze skrýt také klávesou **Esc**. Opětovné spuštění příkazu aktivuje existující instanci.
- **Podržení Super** dočasně ukáže skrytý dock a ponechá fokus stávajícímu oknu. Při překryvu se dock po puštění **Super** skryje, pokud ukazatel není nad dockem a není otevřený výběr oken nebo jiná nabídka. Funguje, když Xfce nemá samostatnou klávesu **Super** přiřazenou k nabídce.
- **← / →** procházejí ikony aplikací, když má dock fokus nebo držíte **Super**. **↑** otevře seznam oken nebo miniatury. V nabídce **↑ / ↓** mění vybrané okno a **↓** pod poslední položkou nabídku zavře. **Enter** potvrdí vybrané okno nebo otevře aplikaci s nejvýše jedním oknem. Puštění **Super** potvrdí pouze výběr v otevřené nabídce oken. Pokud **Super+šipky** používá Xfce k dláždění oken, uvolněte je ve **Správci oken → Klávesnice**, nebo aktivujte dock přes **Super+mezerník**, pusťte **Super** a použijte samotné šipky.
- Karta **Vzhled** nabízí systémový, světlý a tmavý vzhled, velikost ikon, hodiny s datem, režim vždy navrchu a zmenšení docku mimo fokus a ukazatel myši. Přepínač **Animovat rozbalení docku** ovládá plynulé rozbalování i zmenšování.
- V **Nastavení → Vzhled → Náhled oken** lze zvolit **Seznam** nebo **Miniatury** pro myš i klávesnici. Když X11 neposkytne snímek okna, například po jeho minimalizaci, dock použije poslední dostupnou miniaturu nebo ikonu aplikace.

Pokud Xfce používá samostatnou klávesu **Super** pro systémovou nabídku nebo je výchozí zkratka obsazená, dock zkusí **Ctrl+Alt+číslo** a **Ctrl+Alt+mezerník**. Nastavení a bubliny u ikon zobrazují skutečně použité zkratky a případné konflikty. Vlastní zkratka se ukládá ke konkrétní aplikaci a drží se jí i po změně pořadí.

Číselné zkratky používají horní řadu kláves přímo. Na české klávesnici použijte například **Ctrl+Alt+ě** pro druhou pozici, bez Shiftu.

Předvolby se ukládají do `${XDG_CONFIG_HOME:-~/.config}/xulauncher/config.json`. Tato verze sleduje okna a registruje globální klávesové zkratky přes X11. Velikost ikon využívá systémové GTK téma ikon a propojení oken s aplikacemi vychází z identifikátorů souborů `.desktop` a tříd oken X11.
