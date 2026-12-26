import http from 'k6/http';
import { check, group, sleep } from 'k6';
import { Counter } from 'k6/metrics';

const BASE = __ENV.BASE_URL;
const MEDICAMENTS = ['doliprane', 'amoxicilline', 'ibuprofene', 'paracetamol', 'vitamine'];
const POSITIONS = [[31.6295, -7.9811], [31.6340, -8.0100], [31.6200, -7.9900]];
const refus = new Counter('reponses_429');

export const options = {
  scenarios: {
    visiteurs: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: '1m', target: 10 },
        { duration: '2m', target: 30 },
        { duration: '1m', target: 0 },
      ],
      gracefulRampDown: '30s',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<2000'],
    reponses_429: ['count==0'],
  },
};

function visiter(nom, url) {
  const reponse = http.get(url, { tags: { page: nom } });
  if (reponse.status === 429) refus.add(1, { page: nom });
  check(reponse, { [`${nom} : 200`]: (r) => r.status === 200 });
}

export default function () {
  const medicament = MEDICAMENTS[Math.floor(Math.random() * MEDICAMENTS.length)];
  const [lat, lng] = POSITIONS[Math.floor(Math.random() * POSITIONS.length)];
  group('parcours visiteur', () => {
    visiter('accueil', `${BASE}/`);
    sleep(1 + Math.random() * 2);
    visiter('recherche médicament', `${BASE}/api/medications/search?q=${medicament}`);
    sleep(1 + Math.random() * 2);
    visiter('pharmacies proches', `${BASE}/api/pharmacies/nearby?lat=${lat}&lng=${lng}`);
    sleep(1 + Math.random() * 2);
    visiter('pharmacies de garde', `${BASE}/api/pharmacies/garde`);
    sleep(1 + Math.random() * 2);
  });
}
