# PMFE — Plataforma principal EPAL / PROÁGUA

Versão consolidada com o design aprovado, planeamento, importação de assiduidade, testes inicial/final, avaliação da formação por ficha, certificação, relatórios e manual editorial.

Branch de integração: `integracao/pmfe-principal-docker-20261123`. Os colaboradores devem trabalhar na mesma branch aprovada. O histórico anterior permanece disponível; esta integração não reescreve o `main`.

## Executar com Docker

Instalar e iniciar Docker Desktop com contentores Linux. Na raiz do repositório:

```powershell
docker compose up --build -d
docker compose ps
```

Abrir **http://127.0.0.1:8088/entrar/**. A configuração predefinida publica apenas no computador local. Para acesso por outros computadores, o responsável deve configurar o endereço de publicação, os hosts autorizados e o acesso à rede.

A instalação nova começa vazia. Para criar a sua conta numa instalação nova:

```powershell
docker compose exec backend python manage.py createsuperuser
```

Não há utilizadores ou palavras-passe predefinidos. Uma instalação existente deve conservar a sua base e chave; não recriar contas para migrar dados.

O backend inclui Python/Django, Waitress, os modelos de exportação, as fontes e Chromium/Playwright para os PDFs V2. O frontend Nginx serve os recursos visuais. O arranque verifica a linhagem da base, guarda uma cópia anterior quando existe base e aplica apenas migrações compatíveis.

## Dados persistentes e privacidade

Consulte também o [guia de operação, actualização e cópia de segurança](docs/OPERACAO_DOCKER.md).

O volume Compose `database` guarda `/data`: SQLite, `secret.key`, índices privados, documentos e relatórios. O nome completo predefinido é `pmfe-principal_database`.

O Git contém **código, testes, design, modelos vazios e imagens do manual com identificadores ocultados**. Não contém a base dos funcionários, credenciais, certificados pessoais, anexos privados ou cópias operacionais de segurança. Esses dados são transferidos por procedimento privado e nunca por commit.

Não executar `docker compose down -v` sobre uma instalação com dados que devam ser conservados. Os volumes persistem durante a substituição normal dos contentores; continuam a exigir cópias de segurança em armazenamento separado.

O `main` antigo pode ter outra linhagem de migrações. Não reutilizar automaticamente a sua base nem utilizar `migrate --fake` para contornar a verificação.

## Trabalhar com o colaborador

```powershell
git clone --depth 1 --single-branch --branch integracao/pmfe-principal-docker-20261123 https://github.com/elhaitiano/pmfe.git
cd pmfe
docker compose up --build -d
```

Cada instalação tem a sua própria base. GitHub partilha código, não os dados em tempo real. Para trabalharem nos mesmos grupos e resultados, utilizem uma instância central com contas próprias e acesso autorizado.

O desenvolvimento deve ocorrer em `app/` deste repositório. Depois de uma alteração aprovada e testada, actualizar com `docker compose up --build -d`. Evitar editar ficheiros dentro do contentor ou voltar a usar uma cópia antiga do código.

### Actualização publicada em 14/12/2026

- Área A — Percurso Formativo 360º integrada na ficha individual: quatro cartões, oito colunas, pesquisa, filtros, paginação, cronologia e gráficos com dados reais.
- Área B — Avaliação 360º de Desempenho preservada, com as permissões e critérios existentes; ausência de avaliação não é convertida em zero.
- Texto branco dos botões azuis «Lista de presença», preservando os botões secundários, o design e os efeitos.
- Conteúdo do manual e testes actualizados para o percurso formativo.

A clonagem acima obtém apenas o ramo de trabalho e a revisão recente, reduzindo a transferência inicial do histórico. A versão partilhada inclui as fontes, imagens, animações e modelos necessários; os entregáveis de investigação, caches OCR, bases, backups e arquivos Docker permanecem fora do Git. Não remover Chromium/Playwright ou os modelos de exportação: são utilizados pelos PDFs.

O PDF para apreciação da Direcção é entregue separadamente como **versão preliminar 0.1**, com marca de água e rodapé. A emissão definitiva 1.0 exige autorização expressa. Esse ficheiro documental não substitui automaticamente o manual exportado pela aplicação.

Numa cópia já existente, guardar primeiro alterações locais; depois seleccionar o ramo partilhado e actualizar com `git pull --ff-only`. Se houver divergências, conciliá-las antes de reconstruir os contentores. Não executar uma reposição forçada da cópia do colaborador.

## Validar noutra porta, preservando a instalação principal

```powershell
$env:PMF_PORT = '8090'
docker compose -p pmfe-validacao up --build -d
docker compose -p pmfe-validacao ps
```

O projecto de validação utiliza o seu próprio volume. Não é uma cópia automática da base principal. Quando voltar à configuração predefinida, remova a variável da sessão PowerShell: `Remove-Item Env:PMF_PORT`.

## Verificações e diagnóstico

```powershell
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose exec backend python manage.py test training.test_docker_pdf training.test_formation_survey_workflow training.test_attendance_excel training.test_direct_assessments training.test_release_lineage
docker compose logs --tail 100 backend
```

Os testes utilizam uma base de testes; não devem ser executados como ensaios manuais com resultados fictícios na base principal.

## Funcionalidades incluídas

- Dashboard com quatro cartões, horas, H/D, cobertura por Direcção, certificação e Quadro de Excelência.
- Catálogo e grupos, calendário, locais, formadores, inscrições e listas de presença Excel/PDF.
- Modelo e importação de assiduidade, incluindo protecção contra importação repetida.
- Testes inicial/final, progresso em pontos /20 e satisfação directa.
- Avaliação da Formação: fichas por clique, recebidas, rascunhos, confirmação, conclusão/reabertura e exportações V2 Excel/PDF por grupo/Geral.
- Certificados obtidos, emitidos e entregues separados; anexos privados, arquivo e auditoria.
- Ficha individual, histórico, impressão com data/hora e paginação.
- Pesquisa inteligente, painéis de consulta, notificações e português de Portugal.
- Manual com capa EPAL, contracapa, índices navegáveis, 45 capítulos, 72 definições de indicadores, figuras, tabelas e exemplos.

## Regras de cálculo

As horas e a assiduidade utilizam dados confirmados e as durações reais. H/D divide as horas elegíveis por 7; dias efectivos são uma medida distinta, quando há registos diários suficientes. Testes são normalizados pelas suas escalas e o progresso compara os mesmos pares completos. A avaliação anónima soma respostas válidas; Geral não é a média simples das médias de grupos. A obtenção de certificado não implica entrega.

Não é necessário anexar documentos como condição geral para introduzir dados; as confirmações e evidências administrativas específicas continuam a aplicar-se. Consultar o Manual de Utilização para denominadores, exclusões, exemplos e significado de cada indicador.

## Recuperação

Conservar base, chave e documentos/relatórios em conjunto. As cópias automáticas de arranque ficam em `/data/backups`, mas não substituem uma cópia externa. Suspender gravações e seguir um procedimento de recuperação conferido antes de restaurar. Não substituir uma base por uma cópia antiga sem considerar os registos posteriores.
