import { data, int } from "./data";
import { REPO } from "./Methode";
import { Section } from "./ui";

const STEPS = [
  ["Meldungen lesen", "Jeden Morgen lädt Munggi die neuen Meldungen aus dem Schweizerischen Handelsamtsblatt: Handelsregister, Konkurse und Schuldbetreibungen."],
  ["Merkmale bilden", "Für jede Firma entsteht daraus ein Bild ihrer Geschichte: Alter, Rechtsform, Sitzwechsel, Wechsel in der Leitung, Rücktritt der Revisionsstelle, Konkursandrohungen und Verbindungen zu anderen Firmen."],
  ["Risiko schätzen", "Ein statistisches Modell, trainiert auf früheren Konkursen, schätzt die Wahrscheinlichkeit eines Konkurses in den nächsten zwölf Monaten."],
  ["Einstufen und begründen", "Aus der Wahrscheinlichkeit wird eine Klasse von A bis G, zusammen mit den Gründen, die das Risiko erhöhen oder senken."],
];

export function InfoView() {
  return (
    <div className="page info">
      <header className="page-head">
        <div>
          <h2>Über Munggi</h2>
          <p className="muted">
            Munggi ist ein Frühwarnsystem für Konkurse von Schweizer Firmen. Der Name kommt vom Murmeltier, das mit
            einem Pfiff warnt, bevor Gefahr kommt.
          </p>
        </div>
      </header>

      <Section title="Was auf dieser Seite echt ist">
        <div className="info-split">
          <div>
            <h3>Echt, aus allen {int(data.firms)} Firmen</h3>
            <ul>
              <li>Barometer nach Kanton, Branche und Rechtsform</li>
              <li>Verteilung der Firmen auf die Klassen A bis G</li>
              <li>Treffsicherheit des Modells unter Methode</li>
              <li>Rückblick auf Firmen, die in Konkurs gingen und gelöscht sind</li>
            </ul>
          </div>
          <div>
            <h3>Erfunden, zur Vorführung</h3>
            <ul>
              <li>Alle Firmen unter «Firma prüfen»</li>
              <li>Alle Firmen im Portfolio</li>
            </ul>
            <p className="note">
              Ihre Namen beginnen mit «Beispiel», ihre UID-Nummern (CHE-000…) werden nie vergeben. Einstufung und
              Gründe funktionieren genau wie bei echten Firmen.
            </p>
          </div>
        </div>
      </Section>

      <div id="keine-namen">
        <Section title="Warum hier keine echten Firmen stehen">
          <p className="prose">
            Munggi bewertet täglich alle rund {int(data.firms)} aktiven Firmen der Schweiz. In dieser öffentlichen
            Fassung wird davon aktuell keine einzige Einzelbewertung gezeigt, auch nicht für grosse Firmen. Eine Risikoklasse neben einem Firmennamen
            kann Kunden, Lieferanten und Banken verunsichern, auch wenn sie nur eine statistische Schätzung ist und
            die Firma am Ende gesund bleibt. Das wäre unfair gegenüber den vielen Firmen, die trotz hoher Klasse nicht
            in Konkurs gehen, und rechtlich heikel.
          </p>
          <p className="prose">
            Deshalb zeigt diese öffentliche Fassung nur Durchschnittswerte über grosse Gruppen, jede mit mindestens
            200 Firmen. Personen kommen nirgends vor. Intern dienen sie nur in anonymisierter Form dazu, Firmen
            miteinander zu verknüpfen. Die einzige Ausnahme ist der <a href="#rueckblick">Rückblick</a>: Er zeigt
            Firmen, deren Konkurs schon im Amtsblatt stand und die inzwischen gelöscht sind, also rechtlich nicht
            mehr existieren. Wer seine eigene, bestehende Firma sucht, findet sie hier nicht, und das ist so gewollt.
            Einzelbewertungen sind für den internen Einsatz gedacht, etwa in der Kreditprüfung eines Unternehmens,
            und nicht für die Öffentlichkeit.
          </p>
        </Section>
      </div>

      <Section title="So arbeitet Munggi">
        <ol className="info-steps">
          {STEPS.map(([title, text], i) => (
            <li key={title}>
              <span className="num">{i + 1}</span>
              <div>
                <strong>{title}</strong>
                <p>{text}</p>
              </div>
            </li>
          ))}
        </ol>
      </Section>

      <Section title="Gut zu wissen">
        <p className="prose">
          Munggi ist eine statistische Schätzung aus öffentlichen Meldungen und keine Bonitätsauskunft. Es sieht keine
          Bilanzen und keine Zahlungserfahrungen. Eine hohe Klasse ist ein Hinweis zur Prüfung, kein Urteil.
        </p>
        <p className="prose">
          Daten: Schweizerisches Handelsamtsblatt (SHAB), frei zugänglich. Das Bild des Murmeltiers ist mit KI erzeugt
          und zeigt kein bestimmtes Tier. Der ganze Code ist offen auf GitHub.
        </p>
        <p className="links">
          <a href={REPO}>Code auf GitHub</a>
          <a href="#methode">Methode und Güte</a>
        </p>
      </Section>
    </div>
  );
}
