# 릴리스 글 틀

새 버전을 GitHub 릴리스로 올릴 때 쓰는 글입니다. 아래 글을 UTF-8 파일로 저장하고 `X.Y.Z` · 한 줄 요약 · 바뀐 점 · 확인한 것 · 크기 · SHA-256을 채웁니다.

- 올릴 때는 `gh release create` 또는 `gh release edit`에 `--notes-file`로 파일을 넘깁니다. 명령줄에 글을 바로 적으면 한글이 깨질 수 있습니다.
- 그림은 새 태그의 `docs/readme/`에서 가져옵니다. 태그가 생기기 전 미리 보기에서는 보이지 않습니다.
- 말투는 합니다체로 맞춥니다.

```markdown
<p align="center">
<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/zlgbalrsum/twoitch/vX.Y.Z/docs/readme/banner-dark.png"><img src="https://raw.githubusercontent.com/zlgbalrsum/twoitch/vX.Y.Z/docs/readme/banner-light.png" alt="투위치 (Twoitch) — 같이 보는 게임 화면" width="720"></picture>
</p>

<h2 align="center">투위치 (Twoitch) vX.Y.Z</h2>

<p align="center">이번 버전을 한 줄로 적습니다.</p>

<p align="center">
<a href="https://github.com/zlgbalrsum/twoitch/releases/download/vX.Y.Z/twoitch-share-vX.Y.Z.zip"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/zlgbalrsum/twoitch/vX.Y.Z/docs/readme/button-zip-dark.png"><img src="https://raw.githubusercontent.com/zlgbalrsum/twoitch/vX.Y.Z/docs/readme/button-zip-light.png" alt="twoitch-share-vX.Y.Z.zip 다운로드" width="186"></picture></a>
</p>

`Assets`에서 <b>`twoitch-share-vX.Y.Z.zip`</b> 하나만 받으면 됩니다.

### 바뀐 점

- **고친 곳**: 

<details>
<summary><b>처음 설치하기</b></summary>
<br>

1. ZIP의 압축을 원하는 폴더에 풉니다. [Python 3.11 이상](https://www.python.org/downloads/)이 필요합니다.
2. `install-deps.bat`을 더블클릭해 필수 패키지 4개(`mss`, `Pillow`, `requests`, `urllib3`)를 설치합니다. `누르고 말하기` 부품은 쓰지 않으면 `안 깔아요`를 둔 채 `다음`을 누릅니다.
3. `run.bat`을 더블클릭하면 전용 앱 창이 열립니다. AI 키를 넣고 게임 창을 고른 뒤 `보기 시작`을 누릅니다.

</details>

### 확인한 것과 못 한 것

- 확인한 것: 
- 다른 PC에 Python을 새로 설치하는 과정, 독점 전체화면 게임, Windows 10 미만은 확인하지 못했습니다.
- 이상한 곳이 있으면 [깡통 글](https://kkangtong.xyz/posts/179999) 댓글로 알려 주시면 됩니다.

| 항목 | 값 |
|---|---|
| 크기 | ZIP 크기(바이트) |
| SHA-256 | `ZIP의 SHA-256` |
```
