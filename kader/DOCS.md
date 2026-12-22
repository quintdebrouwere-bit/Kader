# Kader

Maakt elke ochtend een krant en later op de dag een fotocollage voor een e-paperkader van 1200 x 1600 met zes kleuren.

## Instellen

- `werkagenda` en `gedeelde_agenda`: de agenda-entiteiten in Home Assistant. Ze worden enkel gelezen.
- `verberg_woorden`: staat een van deze woorden in een afspraak uit de gedeelde agenda, dan toont de krant enkel "Afspraak".
- `krant_om` en `collage_om`: wanneer het kader wakker wordt. De krant wordt 25 minuten vooraf gemaakt, de collage 15 minuten.
- `fotomap`: de map van Shared Album Mgmt binnen de mediamap.
- `sleutel`: leeg laten; de app maakt er zelf een.

## Zelf een collage maken

Zet bij de app "Tonen in zijbalk" aan. Op de pagina Kader kies je 1 tot 6 foto's (uit het album of van je gsm), schik je ze en zet je ze op het kader.
Ze blijven staan tot de volgende krant. Foto's van je gsm komen niet in de gewone collages; de laatste 60 worden bewaard en je kan ze er zelf verwijderen.
Onderaan die pagina staat "Beheer", met de krant, de collage en het adres voor het kader. Elke gebruiker van Home Assistant kan de pagina openen.

## Kleuren

Onder Beheer maak je een kleurproef: vier versies van dezelfde foto op het kader. Kies daarna het nummer dat je het mooist vindt.

## Privacy

- Gemini krijgt enkel openbare nieuwstitels en geeft enkel nummers terug. Geen agenda, geen foto's.
- Gezichten worden op de Pi zelf gezocht. Er wordt niets herkend of bewaard, enkel waar in de foto een gezicht zit.
- Het adres voor het kader bevat een geheime sleutel en werkt enkel op het thuisnetwerk. Zet poort 8321 nooit open op de router.

## Bronnen

xkcd van Randall Munroe (CC BY-NC 2.5). Lettertypes: zie `app/fonts/LICENTIES.txt`. Gezichtsmodel: YuNet van OpenCV Zoo.
