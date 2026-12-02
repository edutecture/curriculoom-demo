# Third-party notices

These notices cover software that is not part of Curriculoom itself.
Curriculoom's own licence is in [LICENSE.md](LICENSE.md).

## htmx (bundled)

- File: `app/ui/static/htmx.min.js`
- Project: htmx, <https://htmx.org/>
- Version: 1.9.12
- Copyright (c) 2020, Big Sky Software
- Licence: BSD 2-Clause

```
BSD 2-Clause License

Copyright (c) 2020, Big Sky Software
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

## Python dependencies

Installed from `requirements.txt` (hash-locked); each keeps its own licence.

## typst (Docker image only)

The Docker image contains the typst compiler for PDF reports: the release
binary of typst 0.13.1 from <https://github.com/typst/typst>, licensed under
Apache-2.0. Its `LICENSE` and `NOTICE` files are in the image at
`/usr/local/share/licenses/typst/`. This repository holds no typst code.

## In the Docker image

`LICENSE.md` and this file are copied into the image at `/srv/`.
