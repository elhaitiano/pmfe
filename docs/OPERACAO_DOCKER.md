# Operação da PMFE com Docker

## Utilização diária

Inicie o Docker Desktop e aguarde até o motor estar disponível. Na pasta deste repositório:

```powershell
docker compose up -d
docker compose ps
```

Abra http://127.0.0.1:8088/entrar/. Numa instalação migrada, os utilizadores e as palavras-passe mantêm-se.

## Alterar e actualizar

Edite os ficheiros de `app/`, execute os testes adequados e registe as alterações na branch de trabalho. Depois:

```powershell
docker compose up --build -d
docker compose ps
```

As imagens contêm o código e os recursos visuais. O volume `database` contém os dados. Actualizar as imagens conserva esse volume.

O primeiro build pode demorar vários minutos: descarrega Python, dependências, fontes e Chromium para os relatórios PDF. Os builds seguintes reutilizam as camadas em cache quando as dependências não mudam.

## Cópia completa dos dados

Para copiar também a chave, os índices privados, os documentos e os relatórios, reserve uma pequena pausa sem gravações e execute na pasta do repositório:

```powershell
$destinoPMFE = Join-Path $env:USERPROFILE ('PMFE-Backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $destinoPMFE
docker compose stop
docker compose cp backend:/data/. $destinoPMFE
docker compose up -d
```

Confirme que a cópia terminou sem erros e que a pasta contém `pmf.sqlite3` e `secret.key`. Guarde-a em armazenamento protegido e separado. Não a coloque no GitHub. Para verificar a cópia da base com Python disponível:

```powershell
python -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print(c.execute('pragma integrity_check').fetchone()[0])" (Join-Path $destinoPMFE 'pmf.sqlite3')
```

O resultado deve ser `ok`. O arranque também cria cópias em `/data/backups/`, mas estas permanecem no mesmo volume e não substituem uma cópia externa.

## Recuperação

Pare os serviços antes de recuperar. Preserve o volume actual e a cópia anterior. Prepare um volume novo a partir da cópia completa, valide a integridade e configure-o antes de voltar a iniciar o backend. Não extraia ficheiros sobre uma base em utilização. Não utilize `down -v` para actualizar: essa opção elimina volumes.

## Colaboração

O colaborador deve seleccionar a branch `integracao/pmfe-principal-docker-20261123`, obter as alterações e executar o Compose desta pasta. Uma instalação nova começa vazia; não recebe automaticamente os dados da instalação principal.

GitHub partilha o código e o histórico de alterações. Para partilhar dados em tempo real, ambos devem aceder à mesma instalação central da PMFE, com contas próprias.

## Diagnóstico

```powershell
docker compose ps
docker compose logs --tail 100 backend
docker compose logs --tail 100 frontend
docker compose exec backend python manage.py check
```

Se a porta 8088 estiver ocupada, identifique o serviço antes de o parar. Não substitua outra base para contornar erros de migração: confirme primeiro a linhagem e a cópia de recuperação.
