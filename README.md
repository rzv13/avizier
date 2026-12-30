<p align="center">
  <img src="custom_components/avizier/brand/icon.png" width="128" alt="Avizier">
</p>

<h1 align="center">Avizier</h1>

<p align="center">
  Întreținerea din <a href="https://www.e-bloc.ro">e-bloc.ro</a>, direct în Home Assistant.<br>
  <em>Romanian building maintenance bills from e-bloc.ro, in Home Assistant.</em>
</p>

<p align="center">Română · <a href="https://github.com/rzv13/avizier/blob/main/README.en.md">English</a></p>

Vezi cât ai de plată și până când, urmărești cheltuielile lunare și trimiți indexul contoarelor fără să mai deschizi aplicația.

- **Funcționează cu verificarea în doi pași**, prin codul primit pe email.
- **Nu îți salvează parola.** O folosește o singură dată, la autentificare.
- **Fără intermediari:** Home Assistant comunică direct cu e-bloc.ro.
- **Mai multe proprietăți:** apartamente, parcări și boxe, din una sau mai multe asociații.

> Proiect independent, neafiliat cu Xisoft sau e-bloc.ro. Folosește [API-ul documentat public de Xisoft](https://www.xisoft.net/articol_api_ebloc.php).

<!-- ha-marketplace:exclude-start -->
## Instalare

**Home Assistant 2026.11 sau mai nou**

1. Mergi la **Setări → Marketplace → Add from link**.
2. Lipește `https://github.com/rzv13/avizier` și apasă **Add**.
3. Instalează **Avizier**, apoi repornește Home Assistant.

**Home Assistant 2026.10:** în HACS, adaugă aceeași adresă la **Custom repositories**, tip *Integration*.

**Manual:** copiază `custom_components/avizier` în `/config/custom_components/` și repornește.
<!-- ha-marketplace:exclude-end -->

## Configurare

1. **Setări → Dispozitive și servicii → Adaugă integrare → Avizier**.
2. Introdu emailul și parola de la e-bloc.ro.
3. Dacă ai verificare în doi pași, introdu codul primit pe email.
4. Alege proprietățile pe care vrei să le urmărești.

Contul a fost creat cu Google, Facebook sau Apple? Setează întâi o parolă în e-bloc.ro.

Din rotița integrării (⚙) schimbi proprietățile, limba, intervalul de actualizare (6–24 de ore, implicit 12) și numărul unui contor, dacă lipsește sau e greșit.

### Limba

Avizier este disponibil în română și engleză. Implicit urmează limba din Home Assistant, dar o poți fixa din **Limba senzorilor**. Alegerea schimbă numele dispozitivelor și senzorilor și mesajele de eroare. ID-urile entităților existente rămân aceleași, deci cardurile și automatizările nu sunt afectate. Formularele, detaliile și stările de tip Da/Nu urmează limba din profilul tău Home Assistant.

## Ce primești

| Dispozitiv | Entități |
|---|---|
| **Cont e-bloc** | total de plată pentru toate proprietățile |
| **Proprietate** | de plată acum, întreținere pe ultima lună (cu istoric), luni neplătite, ultima plată, persoane declarate, index pentru fiecare contor |
| **Asociație** | termen de plată, luna ultimei liste, perioada de trimitere a indecșilor, sesizări deschise, date de contact (dezactivate implicit) |

„De plată acum” este restul de plată: devine 0 după ce plata este înregistrată. Dacă e-bloc.ro nu răspunde, senzorii devin indisponibili, nu 0.

### Trimiterea indexului

Pentru contoarele pe care ai drept să le editezi:

1. Scrie valoarea în **Index nou de trimis**.
2. Apasă **Trimite indexul la e-bloc**.

Nimic nu pleacă până nu apeși butonul. Valorile mai mici decât indexul precedent sunt refuzate. Contoarele care cer fotografie se transmit doar din aplicația e-bloc. Numărul de persoane se declară la fel.

## Exemplu: notificare înainte de scadență

Înlocuiește cele două entități cu ale tale.

```yaml
alias: Întreținere de plătit
triggers:
  - trigger: time
    at: "10:00:00"
conditions:
  - condition: template
    value_template: >
      {% set termen = states('sensor.TERMEN_DE_PLATA') | as_datetime(none) %}
      {{ states('sensor.TOTAL_DE_PLATA') | float(0) > 0 and termen is not none
         and 0 <= (termen.date() - now().date()).days <= 3 }}
actions:
  - action: notify.notify
    data:
      message: >
        Întreținere: {{ states('sensor.TOTAL_DE_PLATA') }} lei,
        până la {{ states('sensor.TERMEN_DE_PLATA') }}.
```

## Confidențialitate

- Parola este transformată în hash și trimisă doar către e-bloc.ro, prin HTTPS. Nu se salvează.
- Sesiunea e-bloc se păstrează în Home Assistant, deci și în backup-uri. Expiră după 90 de zile de nefolosire, iar la ștergerea integrării este închisă.
- Integrarea nu trimite telemetrie.

## Probleme

- **Cere din nou autentificarea:** sesiunea a expirat sau ai schimbat setarea de verificare în doi pași. Introdu parola și, dacă e cazul, codul.
- **Unități greșite la un contor:** tipurile de contor nu sunt explicate în documentația API. Deschide un [issue](https://github.com/rzv13/avizier/issues), fără date personale.

<!-- ha-marketplace:exclude-start -->
## Dezvoltare

```bash
pip install -r requirements_test.txt
ruff check .
pytest
```

`python tools/verifica.py` citește datele din contul tău fără Home Assistant, fără să modifice sau să salveze ceva.
<!-- ha-marketplace:exclude-end -->

## Licență

[MIT](LICENSE)
