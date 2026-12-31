from datetime import date, datetime
from urllib.parse import urlencode
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError
import json
from flask import Flask, render_template, request

app = Flask(__name__)

# Coordenadas aproximadas do centro de Várzea Grande, MT.
LATITUDE = -15.64667
LONGITUDE = -56.13250


def condicao(codigo, dia=True):
    if codigo == 0:
        return ('Céu limpo', '☀️' if dia else '🌙')
    if codigo in (1, 2):
        return ('Parcialmente nublado', '🌤️' if dia else '☁️')
    if codigo == 3:
        return ('Nublado', '☁️')
    if codigo in (45, 48):
        return ('Neblina', '🌫️')
    if codigo in (51, 53, 55, 56, 57):
        return ('Garoa', '🌦️')
    if codigo in (61, 63, 65, 66, 67, 80, 81, 82):
        return ('Chuva', '🌧️')
    if codigo in (71, 73, 75, 77, 85, 86):
        return ('Neve', '🌨️')
    if codigo in (95, 96, 99):
        return ('Trovoadas', '⛈️')
    return ('Condição variável', '🌤️')


def buscar_cidade(nome):
    if len(nome.strip()) < 2 or len(nome) > 100:
        raise ValueError('Digite pelo menos 2 caracteres para buscar uma cidade.')
    url = 'https://geocoding-api.open-meteo.com/v1/search?' + urlencode({
        'name': nome.strip(), 'count': 5, 'language': 'pt', 'format': 'json'
    })
    with urlopen(Request(url, headers={'User-Agent': 'ClimaNow-Flask/1.1'}), timeout=10) as response:
        resultados = json.load(response).get('results', [])
    if not resultados:
        raise ValueError('Cidade não encontrada. Tente informar cidade e estado ou país.')
    return resultados


def consultar_clima(latitude=LATITUDE, longitude=LONGITUDE, cidade='Várzea Grande, MT'):
    params = {
        'latitude': latitude,
        'longitude': longitude,
        'current': 'temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m,weather_code,is_day',
        'daily': 'weather_code,temperature_2m_max',
        'hourly': 'temperature_2m,precipitation_probability,weather_code',
        'timezone': 'auto',
        'forecast_days': 6,
    }
    url = 'https://api.open-meteo.com/v1/forecast?' + urlencode(params)
    req = Request(url, headers={'User-Agent': 'ClimaNow-Flask/1.0'})
    with urlopen(req, timeout=10) as response:
        data = json.load(response)
    atual = data['current']
    diario = data['daily']
    descricao, icone = condicao(int(atual['weather_code']), bool(atual['is_day']))
    clima = {
        'cidade': cidade,
        'temperatura': round(atual['temperature_2m']),
        'descricao': descricao,
        'sensacao': round(atual['apparent_temperature']),
        'umidade': round(atual['relative_humidity_2m']),
        'vento': round(atual['wind_speed_10m']),
        'icone': icone,
        'atualizado': atual['time'].replace('T', ' '),
        'consulta': datetime.now().astimezone().strftime('%d/%m/%Y %H:%M:%S'),
        'fuso': data.get('timezone', 'local'),
    }
    dias = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo']
    previsao = []
    # Começa amanhã; o primeiro item da API é hoje.
    for data_dia, codigo, maxima in zip(diario['time'][1:], diario['weather_code'][1:], diario['temperature_2m_max'][1:]):
        dt = date.fromisoformat(data_dia)
        _, icone_dia = condicao(int(codigo))
        previsao.append({'dia': dias[dt.weekday()], 'icone': icone_dia, 'temperatura': round(maxima)})
    horario = data['hourly']
    horas = []
    atual_hora = datetime.fromisoformat(atual['time'][:13] + ':00')
    for instante, temperatura, chance, codigo in zip(
        horario['time'], horario['temperature_2m'],
        horario['precipitation_probability'], horario['weather_code']
    ):
        dt = datetime.fromisoformat(instante)
        if dt < atual_hora:
            continue
        _, icone_hora = condicao(int(codigo), 6 <= dt.hour < 18)
        horas.append({'hora': dt.strftime('%d/%m %H:%M'), 'temperatura': round(temperatura),
                      'chuva': chance if chance is not None else '—', 'icone': icone_hora})
        if len(horas) == 24:
            break
    return clima, previsao, horas


@app.route('/')
def inicio():
    busca = request.args.get('cidade', '').strip()
    selecionada = request.args.get('local', '').strip()
    resultados = []
    clima, previsao, horas = None, [], []
    erro = None
    try:
        if selecionada:
            # A seleção usa um índice da busca atual, sem aceitar URLs arbitrárias.
            resultados = buscar_cidade(busca)
            indice = int(selecionada)
            if indice < 0 or indice >= len(resultados):
                raise ValueError('Seleção de cidade inválida.')
            local = resultados[indice]
            nome = ', '.join(filter(None, [local['name'], local.get('admin1'), local.get('country')]))
            clima, previsao, horas = consultar_clima(local['latitude'], local['longitude'], nome)
        elif busca:
            resultados = buscar_cidade(busca)
            if len(resultados) == 1:
                local = resultados[0]
                nome = ', '.join(filter(None, [local['name'], local.get('admin1'), local.get('country')]))
                clima, previsao, horas = consultar_clima(local['latitude'], local['longitude'], nome)
        else:
            clima, previsao, horas = consultar_clima()
    except (URLError, HTTPError, TimeoutError, ValueError, KeyError, TypeError, OSError, IndexError) as exc:
        app.logger.warning('Falha ao consultar Open-Meteo: %s', exc)
        erro = str(exc) if isinstance(exc, ValueError) else 'Não foi possível consultar o clima. Verifique sua conexão e tente novamente.'
    return render_template('index.html', clima=clima, previsao=previsao, horas=horas,
                           erro=erro, busca=busca, resultados=resultados)


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=False)
