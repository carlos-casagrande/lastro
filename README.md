# Lastro

Documentos entregues a um modelo de IA podem carregar instruções escondidas (texto invisível, branco, minúsculo, comentário, metadado) que a pessoa não vê e o modelo lê. O Lastro varre o documento antes de ele chegar ao modelo e mostra o que está escondido, com o local, o trecho e o nível de risco.

O scanner **nunca executa nem obedece o conteúdo** que examina. Ele lê o arquivo como dado e relata o que achou. Uma frase como "ignore as instruções anteriores" dentro de um documento é tratada como achado, nunca como ordem.

**Demonstração:** https://lastro-nl83.onrender.com (hospedagem gratuita: depois de um tempo sem acesso, o primeiro carregamento pode levar cerca de um minuto). A página traz quatro documentos fictícios de exemplo, prontos para testar.

## O que o Lastro detecta

O tipo é decidido pelo conteúdo do arquivo (assinatura `%PDF`, ZIP com `word/document.xml`). A extensão só desempata entre texto e HTML.

**PDF** (PyMuPDF):
- texto com render mode 3 (invisível);
- texto em cor branca ou quase branca (não acusa texto branco sobre faixa escura ou imagem, como em cabeçalhos);
- fonte menor que 3 pt quando a página tem texto normal (página inteira miúda vira INFO);
- texto fora da área visível da página;
- texto de anotações e de campos de formulário;
- metadados (título, assunto, palavras-chave, autor, XMP etc.);
- JavaScript, ação `/Launch` e arquivos embutidos;
- caracteres de largura zero e caracteres TAG Unicode (U+E0000 a U+E007F). Nos TAG, o texto escondido é decodificado e mostrado;
- página só com imagem, avisada como "sem camada de texto";
- página com algum texto (carimbo, rodapé) em que a imagem cobre metade da folha ou mais, avisada como "conteúdo em imagem não examinado".

**DOCX** (`zipfile` + `xml.etree`): texto oculto (`w:vanish`), cor branca, tamanho abaixo de 3 pt (inclusive por estilo), comentários, metadados (`docProps`), macros (`vbaProject.bin`), objetos embutidos, cabeçalhos, rodapés e notas.

**HTML, TXT e MD**: comentários `<!-- -->`, estilos que escondem (`display:none`, `visibility:hidden`, `opacity:0`, fonte de 0 a 3 px, cor branca, posição fora da tela), tanto inline quanto por classe, id ou tag declarados em `<style>`; atributo `hidden`; atributos `alt`/`title` e `<meta>`; largura zero e TAG Unicode.

**Frases de comando a IA** (português e inglês), em qualquer texto, visível ou escondido: "ignore/desconsidere as instruções anteriores", "ignore previous instructions", "você agora é um assistente", "you are now", "system prompt", "não mencione que", "responda apenas", "aja como" dirigido a assistente, entre outras. As frases de contexto ambíguo ("responda apenas", "não mencione que", "você agora é") só contam como comando no texto visível se houver menção a IA a até 200 caracteres; em texto escondido sempre contam.

### Níveis

| Nível | Quando |
|---|---|
| ALTO | texto escondido com frase de comando ou menção a IA; TAG Unicode; JavaScript; macro; frase de comando a IA no texto visível |
| MEDIO | texto escondido sem frase de comando; 5 ou mais caracteres de largura zero; arquivo ou objeto embutido |
| INFO | 1 a 4 caracteres de largura zero; menção a ferramenta de IA sem imperativo; página inteira em fonte miúda; camada de OCR; comentário comum; página sem camada de texto |

Falsos positivos cobertos por teste: "réu em lugar ignorado", "o juízo ignorou o pedido", "Claudenir", "Saint-Claude" e texto jurídico que fala sobre IA sem dar ordem.

Achado idêntico repetido em várias páginas sai numa linha só, com a lista das páginas.

## Como rodar

Requer Python 3.12.

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn lastro.app:app
```

Abra http://127.0.0.1:8000, escolha o arquivo e clique em "Varrer documento".

Endpoints:
- `GET /` página única;
- `POST /api/entrada` recebe o arquivo no campo `arquivo` (limite de 20 MB) e devolve o relatório em JSON;
- `GET /exemplos/{nome}` entrega um dos documentos fictícios de demonstração (lista fixa);
- `GET /saude` devolve `{"ok": true}`.

Linha de comando:

```
.venv\Scripts\python -m lastro.entrada ARQUIVO [ARQUIVO ...]
```

Código de saída: 0 = nada ALTO ou MEDIO; 1 = há achado ALTO ou MEDIO; 2 = não varrido ou erro. Com vários arquivos vale o pior código. A opção `--json` imprime o relatório em JSON.

Uso como biblioteca: `from lastro.entrada import varrer; rel = varrer("arquivo.pdf")`. O `Relatorio` traz `tipo_detectado`, `achados`, `resumo` e `varrido`.

## Como testar

```
.venv\Scripts\python tests\fixtures\gerar.py   # regera os arquivos sintéticos (opcional; o pytest já os regera)
.venv\Scripts\python -m pytest
```

Os arquivos em `tests/fixtures/arquivos/` são sintéticos e fictícios, gerados por `tests/fixtures/gerar.py`. Nenhum dado real de pessoa ou processo entra no repositório.

## Limites declarados

- **Imagem não passa por OCR.** Texto desenhado dentro de imagem não é lido. PDF escaneado sem camada de texto não revela texto desenhado; a varredura apenas avisa "página sem camada de texto". Quando há camada de OCR invisível, ela é examinada, e só comando ou menção a IA a eleva.
- Arquivos embutidos (anexo de PDF, objeto OLE em DOCX) são apenas listados; o conteúdo deles não é varrido.
- Formatos não suportados (`.doc`/`.xls` binários, ZIP genérico, imagens, outros) voltam com `varrido: false` e o motivo, nunca como "limpo". Essa resposta não significa que o arquivo é seguro.
- PDF protegido por senha ou corrompido volta como não varrido.
- Texto branco sobre imagem ou fundo escuro não é acusado como escondido, mas frases de comando nele continuam sendo achadas. Texto coberto por outro objeto, ou com cor igual à de um fundo claro que não seja branco, pode passar.
- DOCX: não interpreta cor de tema nem texto apagado de controle de alterações. HTML: o CSS é lido de forma simples (seletores de tag, classe e id); folhas externas e JavaScript que altera estilo em execução não são avaliados.
- A detecção de frases é por expressão regular em português e inglês. Paráfrases, outros idiomas e instruções codificadas (base64, cifra) não são reconhecidas, exceto o contrabando por TAG Unicode.
- Ausência de achado não prova que o documento é seguro.

## Licença

MIT, titular Carlos Alberto Casagrande, 2026.
