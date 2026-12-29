// As casas trocam de final (.cyou, .xyz, .fun...): o que identifica e o nome do site.
const NOMES_CASAS = [[/^br365$/, 'BR365'], [/^99play$/, '99play'], [/^velvetspin$/, 'VelvetSpin'], [/^bee?tou$/, 'Betou'], [/^betaro(bet)?$/, 'Betaro'], [/^jogada7(-\d+)?$/, 'Jogada7']];
const siteDe = host => host.split('.').slice(/\.(com|bet|net|org)\.br$/.test(host) ? -3 : -2).join('.');
const casaDe = host => NOMES_CASAS.find(([r]) => r.test(siteDe(host).split('.')[0]))?.[1] || null;
// Casa fora da lista: usa o nome do site. farbet.com -> Farbet
const nomeDe = host => casaDe(host) || siteDe(host).split('.')[0].replace(/^./, l => l.toUpperCase()).slice(0, 30);
const conhecido = site => chrome.runtime.getManifest().content_scripts[0].matches.includes(`https://*.${site}/*`);
const liberado = async host => conhecido(siteDe(host)) || chrome.permissions.contains({origins: [`https://*.${siteDe(host)}/*`]});
