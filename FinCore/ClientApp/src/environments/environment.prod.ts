import { Env } from '../app/models/Entities';

export const environment: Env = {
  production: true,
  // Served by Kestrel directly (scripts/run.sh, http://host:2020): the API is at /api.
  // Otherwise the app sits behind the nginx `/fincore/` proxy described in README.md.
  baseURL: window.location.port === '2020'
    ? `http://${window.location.hostname}:2020`
    : `http://${window.location.hostname}:2020/fincore`,
  wsURL: `ws://${window.location.hostname}:2021`,
  dateFormat: "yyyy-MM-dd'T'HH:mm:ss'Z'",
  shortDateFormat: 'yyyy-MM-dd'
};

import config from 'devextreme/core/config';
import { licenseKey } from '../devextreme-license';

config({ licenseKey });
