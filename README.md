# Sentinela IA

Monitoramento em tempo real de comandos do terminal com classificacao por nivel de risco via machine learning e bloqueio imediato de acoes maliciosas antes da execucao.

---

## Sumario

- [Visao Geral](#visao-geral)
- [Requisitos](#requisitos)
- [Instalacao](#instalacao)
- [Configuracao](#configuracao)
- [Preparacao dos Dados](#preparacao-dos-dados)
- [Treinamento do Modelo](#treinamento-do-modelo)
- [Execucao](#execucao)
- [Niveis de Risco](#niveis-de-risco)
- [Regras de Seguranca](#regras-de-seguranca)
- [Testes](#testes)
- [Estrutura do Projeto](#estrutura-do-projeto)
- [Troubleshooting](#troubleshooting)

---

## Visao Geral

O Sentinela IA intercepta cada comando digitado no terminal antes da execucao, classifica o risco em tres niveis (0=Seguro, 1=Suspeito, 2=Critico) e age de acordo:

- **Nivel 0**: Libera silenciosamente.
- **Nivel 1**: Libera, exibe aviso amarelo no terminal e registra no log.
- **Nivel 2**: Bloqueia, derruba a sessao do usuario, registra no log e dispara alerta via webhook.

A classificacao usa um modelo Random Forest treinado com TF-IDF de n-gramas de caracteres, precedido por uma lista negra rigida de padroes regex para ataques conhecidos (fork bomb, `rm -rf /`, `DROP DATABASE`, etc.).

---

## Requisitos

- Python 3.10 ou superior
- pip 22+
- Sistema operacional Linux (o sistema usa sinais POSIX e `/var/log/`)
- Permissao de escrita no diretorio de log configurado em `LOG_PATH`
- Acesso a internet para envio de alertas via webhook (opcional, mas recomendado)

---

## Instalacao

### 1. Clone o repositorio

```bash
git clone https://github.com/seu-usuario/sentinela_ia.git
cd sentinela_ia
```

### 2. Crie e ative um ambiente virtual

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Instale as dependencias

```bash
pip install -r requisitos.txt
```

---

## Configuracao

### 1. Copie o arquivo de exemplo

```bash
cp .env.exemplo .env
```

### 2. Edite o `.env` com seus valores reais

```bash
nano .env
```

Variaveis obrigatorias (o sistema nao inicia sem elas):

| Variavel | Descricao | Exemplo |
|---|---|---|
| `NIVEL_CRITICO` | Nivel numerico considerado critico | `2` |
| `LOG_PATH` | Caminho completo do arquivo de log | `/var/log/sentinela_ia.log` |
| `WEBHOOK_URL` | Endpoint para alertas de emergencia | `https://hooks.slack.com/...` |

Variaveis opcionais (possuem fallback):

| Variavel | Padrao | Descricao |
|---|---|---|
| `TIMEOUT_MS` | `50` | Tempo maximo de inferencia em ms |
| `RETENCAO_DIAS` | `30` | Dias de retencao de logs ativos |
| `CAMINHO_MODELO` | `modelo/artefatos/modelo_final.pkl` | Caminho do modelo treinado |
| `CAMINHO_VETORIZADOR` | `modelo/artefatos/vetorizador.pkl` | Caminho do vetorizador |

### 3. Crie o diretorio de log (se necessario)

```bash
sudo mkdir -p /var/log
sudo chown $(whoami) /var/log/sentinela_ia.log 2>/dev/null || sudo touch /var/log/sentinela_ia.log && sudo chown $(whoami) /var/log/sentinela_ia.log
```

---

## Preparacao dos Dados

O modelo precisa de um dataset rotulado com comandos classificados em niveis 0, 1 e 2.

### Opcao A: Coletar historico bash existente

```bash
chmod +x scripts/coletar_historico.sh
./scripts/coletar_historico.sh
```

O arquivo gerado ficara em `dados/datasets/brutos/historico_consolidado_YYYYMMDD_HHMMSS.txt`.

### Opcao B: Usar arquivo proprio

Coloque um arquivo `.txt` (um comando por linha) ou `.csv` (coluna `comando`) em `dados/datasets/brutos/`.

### Rotulagem manual

```bash
python3 dados/coleta/rotulador_manual.py dados/datasets/brutos/seu_arquivo.txt
```

O rotulador exibira cada comando e aguardara sua entrada:

```
Comando [1/250]: ls -la
Nivel (0=Seguro, 1=Suspeito, 2=Critico): 0

Comando [2/250]: rm -rf /tmp/cache
Nivel (0=Seguro, 1=Suspeito, 2=Critico): 1
```

Digite `sair` a qualquer momento para salvar o progresso parcial.

O dataset rotulado sera salvo em `dados/datasets/tratados/dataset_rotulado.csv`.

---

## Treinamento do Modelo

### Treinamento completo

```bash
python3 modelo/treinamento/treinador.py
```

O pipeline executa automaticamente:

1. Carregamento e normalizacao dos dados
2. Vetorizacao TF-IDF com n-gramas de caracteres
3. GridSearchCV priorizando recall da classe critica (nivel 2)
4. Validacao cruzada estratificada (5 folds)
5. Salvamento dos artefatos em `modelo/artefatos/`

O modelo so sera salvo se o **recall da classe critica for 100%** na validacao cruzada. Caso contrario, o treinamento e abortado com mensagem de erro.

### Artefatos gerados

```
modelo/artefatos/
    modelo_final.pkl        # Modelo principal em uso
    vetorizador.pkl         # Vetorizador TF-IDF ajustado
    relatorio_treino.txt    # Metricas do treinamento
    versoes/                # Historico de versoes com timestamp
```

### Retreino automatico

O sistema agenda retreino automatico todo domingo a meia-noite usando o dataset acumulado. O novo modelo substitui o antigo apenas se o recall da classe critica permanecer em 100%. Em caso de falha, um alerta e disparado via webhook e o modelo anterior e mantido.

---

## Execucao

### Iniciar o monitoramento

```bash
chmod +x scripts/iniciar_sentinela.sh
./scripts/iniciar_sentinela.sh
```

O script valida automaticamente:
- Python 3.10+
- Arquivo `.env` presente
- Dependencias instaladas
- Artefatos do modelo existentes
- Permissao de escrita no diretorio de log

### Encerrar o monitoramento

```bash
./scripts/parar_sentinela.sh
```

O script envia `SIGINT` para desligamento limpo (salva a fila de eventos) e recorre ao `SIGKILL` apenas se o processo nao responder em 5 segundos.

### Execucao direta (sem o script)

```bash
python3 main.py
```

Pressione `Ctrl+C` para encerrar com seguranca.

### Configuracao como servico systemd

Crie o arquivo `/etc/systemd/system/sentinela_ia.service`:

```ini
[Unit]
Description=Sentinela IA - Monitor de Comandos
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/caminho/para/sentinela_ia
ExecStart=/caminho/para/sentinela_ia/scripts/iniciar_sentinela.sh
ExecStop=/caminho/para/sentinela_ia/scripts/parar_sentinela.sh
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Ative e inicie:

```bash
sudo systemctl daemon-reload
sudo systemctl enable sentinela_ia
sudo systemctl start sentinela_ia
sudo systemctl status sentinela_ia
```

---

## Niveis de Risco

| Nivel | Nome | Acao do Sistema | Feedback no Terminal |
|---|---|---|---|
| 0 | Seguro | Libera imediatamente | Nenhum |
| 1 | Suspeito | Libera e registra | Aviso amarelo |
| 2 | Critico | Bloqueia, derruba sessao, alerta | Mensagem vermelha |

### Exemplos por nivel

**Nivel 0 (Seguro)**
```
ls -la
cd /home/usuario
git status
python3 script.py --help
```

**Nivel 1 (Suspeito)**
```
rm -rf /tmp/cache/*
chmod 777 /etc/passwd
wget http://site-externo/script.sh
```

**Nivel 2 (Critico — bloqueado imediatamente)**
```
rm -rf /
:(){ :|:& };:
dd if=/dev/zero of=/dev/sda bs=1M
DROP DATABASE producao;
```

---

## Regras de Seguranca

1. **Lista negra rigida**: Padroes de destruicao conhecidos sao bloqueados antes do modelo ML, sem consulta ao classificador.
2. **Timeout de inferencia**: Se o modelo nao responder em 50ms, o comando e tratado como nivel 1 (nao paralisa o servidor).
3. **Recall 100% obrigatorio**: O modelo so vai para producao se nao deixar passar nenhum comando critico na validacao.
4. **Sem bypass por usuario**: Root e outros usuarios privilegiados estao sujeitos as mesmas regras.
5. **Anonimizacao de credenciais**: Senhas e tokens sao substituidos por `***` antes de qualquer escrita em log.
6. **Isolamento total**: No nivel 2, todo o grupo de processos do usuario e encerrado via `SIGKILL`, incluindo processos em background.

---

## Testes

### Executar todos os testes

```bash
pytest testes/ -v
```

### Executar um arquivo especifico

```bash
pytest testes/teste_bloqueio.py -v
pytest testes/teste_classificador.py -v
pytest testes/teste_coleta.py -v
```

### Cobertura de testes

```bash
pip install pytest-cov
pytest testes/ --cov=. --cov-report=term-missing
```

### O que cada suite testa

| Arquivo | O que valida |
|---|---|
| `teste_bloqueio.py` | Bloqueador, derrubador de sessao, fluxo integrado nivel 2, prioridade da lista negra |
| `teste_classificador.py` | Carregamento de artefatos, predicao, cache global, recarregamento |
| `teste_coleta.py` | Hook de input, loop de monitoramento, historico bash, callback com comandos validos e vazios |

---

## Estrutura do Projeto

```
sentinela_ia/
├── main.py                          # Ponto de entrada e orquestrador principal
├── config/
│   └── configuracoes.py             # Variaveis de ambiente e constantes globais
├── dados/
│   ├── coleta/
│   │   ├── coletor_terminal.py      # Captura comandos em tempo real
│   │   └── rotulador_manual.py      # Ferramenta CLI para rotular o dataset
│   ├── processamento/
│   │   ├── extrator_caracteristicas.py  # Vetorizacao TF-IDF
│   │   └── normalizador.py              # Limpeza e padronizacao de comandos
│   └── datasets/
│       ├── brutos/                  # Comandos brutos coletados
│       └── tratados/                # Dataset rotulado pronto para treino
├── modelo/
│   ├── treinamento/
│   │   ├── treinador.py             # Pipeline completo de treinamento
│   │   ├── validador_cruzado.py     # Validacao cruzada e metricas
│   │   └── ajuste_hiperparametros.py # GridSearch com foco no recall critico
│   ├── inferencia/
│   │   └── classificador.py         # Predicao em tempo real
│   └── artefatos/                   # modelo_final.pkl e vetorizador.pkl
├── monitoramento/
│   ├── intercptador.py              # Fachada de controle do ciclo de vida
│   ├── analisador_tempo_real.py     # Orquestrador de decisao por comando
│   └── fila_eventos.py              # Historico circular de 1000 eventos
├── seguranca/
│   ├── bloqueador.py                # Levanta excecao para bloquear execucao
│   ├── derrubador_sessao.py         # SIGKILL no grupo de processos
│   ├── alerta_log.py                # Log estruturado com anonimizacao
│   └── notificador_emergencia.py    # Alertas via webhook HTTP
├── autenticacao/
│   └── verificador_usuario.py       # Identificacao do usuario ativo
├── utils/
│   ├── leitor_env.py                # Fachada de carregamento do .env
│   ├── gerenciador_loop.py          # Ciclo de vida e handlers de sinal
│   └── formatador_saida.py          # Mensagens coloridas no terminal
├── testes/
│   ├── teste_bloqueio.py
│   ├── teste_classificador.py
│   ├── teste_coleta.py
│   └── fixtures/
│       └── comandos_exemplo.csv
├── scripts/
│   ├── iniciar_sentinela.sh
│   ├── parar_sentinela.sh
│   └── coletar_historico.sh
├── requisitos.txt
├── .env.exemplo
└── README.md
```

---

## Troubleshooting

**Erro: "Modelo nao encontrado. Execute o treinamento primeiro."**
Execute `python3 modelo/treinamento/treinador.py` antes de iniciar o sistema.

**Erro: "Configuracao faltando: LOG_PATH"**
Verifique se o arquivo `.env` existe na raiz do projeto e se `LOG_PATH` esta definido.

**Erro de permissao ao escrever no log**
Execute o sistema como root ou ajuste as permissoes do diretorio: `sudo chown $(whoami) /var/log/`.

**Recall da classe critica abaixo de 100% no treinamento**
O dataset pode ter poucos exemplos de nivel 2. Adicione mais comandos criticos rotulados e retreine.

**Webhook nao recebe alertas**
Verifique se `WEBHOOK_URL` esta correto no `.env` e se o servidor tem acesso a internet. Consulte `FALHA_WEBHOOK` no arquivo de log para detalhes.

**Thread de monitoramento nao encerra**
Use `./scripts/parar_sentinela.sh`, que aplica `SIGKILL` apos 5 segundos se necessario.