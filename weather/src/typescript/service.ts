/** WeatherByZip v1 synthetic HTTP service; Node standard library only. */
import { createServer, request } from 'node:http';
import type { IncomingMessage, ServerResponse } from 'node:http';

type RecordValue = Record<string, unknown>;
type Result = { status: number; body: RecordValue };
type Configuration = { port: number; providerPort: number; now: number };

function configure(): Configuration {
  const portText = process.env.WEATHER_PORT ?? '';
  const url = process.env.WEATHER_PROVIDER_URL ?? '';
  const nowText = process.env.WEATHER_NOW ?? '';
  const matched = /^http:\/\/127\.0\.0\.1:([0-9]+)$/.exec(url);
  const isDigits = (s: string) => /^[0-9]+$/.test(s) && !/[^0-9]/.test(s);
  if (!matched || matched[0] !== url || !isDigits(portText) || !isDigits(nowText)) throw new Error('configuration');
  const port = Number(portText), providerPort = Number(matched[1]), now = Number(nowText);
  if (![port, providerPort].every(p => Number.isInteger(p) && p >= 1 && p <= 65535) || !Number.isSafeInteger(now) || now < 0) {
    throw new Error('configuration');
  }
  return {port, providerPort, now};
}

const err = (status: number, code: string): Result => ({status, body: {error: {code}}});
const integerIn = (v: unknown, lo: number, hi: number): v is number => typeof v === 'number' && Number.isInteger(v) && v >= lo && v <= hi;

function validate(payload: unknown, zip: string, now: number): Result {
  if (typeof payload !== 'object' || payload === null || Array.isArray(payload)) return err(502, 'INVALID_PROVIDER_DATA');
  const {zipCode, location, temperature, conditions, observedAt, source} = payload as RecordValue;
  if (zipCode !== zip || typeof location !== 'string' || !location.trim() || !integerIn(temperature, -150, 150)
    || typeof conditions !== 'string' || !['clear','cloudy','rain','snow','fog'].includes(conditions)
    || !integerIn(observedAt, 0, 4102444800) || source !== 'synthetic-weather') return err(502, 'INVALID_PROVIDER_DATA');
  if (observedAt > now) return err(502, 'INVALID_PROVIDER_DATA');
  if (now - observedAt > 900) return err(503, 'STALE_OBSERVATION');
  return {status: 200, body: {zipCode, location, temperature, unit: 'F', conditions, observedAt, source}};
}

function queryProvider(zip: string, settings: Configuration): Promise<Result> {
  return new Promise(resolve => {
    let finished = false;
    const settle = (value: Result) => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      resolve(value);
    };
    const fail = () => settle(err(503, 'PROVIDER_UNAVAILABLE'));
    const req = request({host: '127.0.0.1', port: settings.providerPort, method: 'GET', path: '/observations/' + zip, agent: false}, provider => {
      if (provider.statusCode !== 200) {
        settle(provider.statusCode === 404 ? err(404, 'UNKNOWN_ZIP') : err(503, 'PROVIDER_UNAVAILABLE'));
        provider.on('error', () => {});
        provider.destroy();
        return;
      }
      const chunks: Buffer[] = [];
      provider.on('data', (chunk: Buffer) => chunks.push(chunk));
      provider.on('error', fail);
      provider.on('aborted', fail);
      provider.on('end', () => {
        let payload: unknown;
        try {
          payload = JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(Buffer.concat(chunks)));
        } catch {
          settle(err(502, 'INVALID_PROVIDER_DATA'));
          return;
        }
        settle(validate(payload, zip, settings.now));
      });
    });
    req.on('error', fail);
    const timer = setTimeout(() => {
      fail();
      req.destroy();
    }, 1900);
    req.end();
  });
}

async function handle(req: IncomingMessage, res: ServerResponse, config: Configuration): Promise<void> {
  const target = req.url ?? '';
  const query = target.indexOf('?');
  const path = query < 0 ? target : target.slice(0, query);
  const zip = path.slice('/weather/'.length);
  let result: Result;
  if (!path.startsWith('/weather/')) result = err(404, 'NOT_FOUND');
  else if (req.method !== 'GET') result = err(405, 'METHOD_NOT_ALLOWED');
  else if (query >= 0 || zip.length !== 5 || /[^0-9]/.test(zip)) result = err(400, 'INVALID_ZIP');
  else result = await queryProvider(zip, config);
  const body = JSON.stringify(result.body);
  res.writeHead(result.status, {'Content-Type': 'application/json; charset=utf-8', 'Content-Length': Buffer.byteLength(body)});
  res.end(body);
}

try {
  const config = configure();
  const server = createServer((req, res) => {
    void handle(req, res, config).catch(() => {
      if (!res.headersSent) res.writeHead(503, {'Content-Type':'application/json; charset=utf-8'});
      res.end(JSON.stringify({error: {code: 'PROVIDER_UNAVAILABLE'}}));
    });
  });
  server.on('error', () => { console.error('unable to bind'); process.exit(1); });
  server.listen(config.port, '127.0.0.1');
} catch {
  console.error('invalid configuration');
  process.exit(1);
}
