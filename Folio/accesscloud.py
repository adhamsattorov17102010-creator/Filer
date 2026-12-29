# SPDX-License-Identifier: AGPL-3.0-or-later
"""Desktop OAuth. Interactive opt-in only, no persistent token or refresh token."""

import base64, hashlib, secrets, re
from urllib.parse import parse_qs, urlsplit, urlencode
from folio import require

GOOGLE = "Google Drive"
MICROSOFT = "OneDrive"
MS = "https://login.microsoftonline.com/common/oauth2/v2.0/"


def credentials(a, port, upload):
    g = a["provider"] == GOOGLE
    client = a.get("client_id", "").strip()
    require(
        a["provider"] in (GOOGLE, MICROSOFT) and client,
        "Enter the provider’s desktop app client ID or use a temporary token.",
    )
    if g:
        require(
            re.fullmatch(r"[a-zA-Z0-9.-]+\.apps\.googleusercontent\.com", client),
            "Enter a Google desktop client ID.",
        )
    else:
        require(
            re.fullmatch(r"(?i)[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", client),
            "Enter the application ID of a registered Microsoft desktop app.",
        )
    scope = (
        "https://www.googleapis.com/auth/drive." + ("file" if upload else "readonly")
        if g
        else "https://graph.microsoft.com/Files.Read" + ("Write" if upload else "")
    )
    uri = ("http://127.0.0.1:" if g else "http://localhost:") + str(port) + "/"
    secret = secrets.token_urlsafe(56)
    state = secrets.token_urlsafe(32)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(secret.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    query = dict(
        client_id=client,
        redirect_uri=uri,
        response_type="code",
        scope=scope,
        state=state,
        code_challenge_method="S256",
        code_challenge=challenge,
        prompt="select_account",
    )
    if g:
        query["access_type"] = "online"
    url = (
        ("https://accounts.google.com/o/oauth2/v2/auth" if g else MS + "authorize")
        + "?"
        + urlencode(query)
    )
    request = dict(
        client_id=client,
        redirect_uri=uri,
        code_verifier=secret,
        grant_type="authorization_code",
    )
    if g and a.get("secret"):
        request["client_secret"] = a["secret"]
    return url, state, request


def callback(target, state):
    url = urlsplit(target)
    if url.netloc or url.scheme or url.path != "/":
        return None
    q = parse_qs(url.query, max_num_fields=32)
    states = q.get("state", [])
    if len(states) != 1 or not secrets.compare_digest(
        states[0].encode(), state.encode()
    ):
        return None
    if q.get("error"):
        return ""
    codes = q.get("code", [])
    return codes[0] if len(codes) == 1 else None


def exchange(a):
    import requests, governance

    governance.outbound(a["operation"], a)
    governance.check("network")
    endpoint = (
        "https://oauth2.googleapis.com/token"
        if a["provider"] == GOOGLE
        else MS + "token"
    )
    governance.check("network", address=endpoint)
    try:
        with requests.Session() as session:
            session.trust_env = False
            r = session.post(
                endpoint, data=a["request"], timeout=(8, 25), allow_redirects=False
            )
            if r.status_code == 200:
                token = r.json()["access_token"]
                if (
                    isinstance(token, str)
                    and token
                    and token.isascii()
                    and token.isprintable()
                ):
                    return token
    except (requests.RequestException, KeyError, TypeError, ValueError):
        pass
    raise ValueError(
        "Sign-in failed. Verify the desktop app registration, redirect URI and account permissions."
    )


def login(w, a, key):
    import studio as S, governance
    from PySide6.QtNetwork import QTcpServer, QHostAddress
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtCore import QTimer, QUrl

    governance.outbound(key, a)
    governance.check("network")
    d, l = S.dialog(w, "Connect storage", 450, 218)
    server = QTcpServer(d)
    try:
        require(
            server.listen(QHostAddress.SpecialAddress.LocalHost, 0),
            "Unable to reserve a local sign-in callback.",
        )
        url, state, args = credentials(a, server.serverPort(), key == "upload")
        S.hint(
            l,
            "Sign in with your provider in the system browser. Filer receives access for this operation only. Cancel to stop waiting.",
        )
        S.buttons(l, d, None)

        def incoming():
            sock = server.nextPendingConnection()
            sock.setReadBufferSize(16384)

            def receive():
                if not sock.canReadLine():
                    if sock.bytesAvailable() >= 16384:
                        sock.abort()
                    return
                result = None
                try:
                    method, target, _ = (
                        bytes(sock.readLine()).decode("ascii").strip().split(" ")
                    )
                    if method == "GET":
                        result = callback(target, state)
                except (UnicodeError, ValueError):
                    pass
                sock.readyRead.disconnect(receive)
                body = b"Return to Filer." if result else b"Sign-in was not completed."
                sock.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nCache-Control: no-store\r\nReferrer-Policy: no-referrer\r\nConnection: close\r\n\r\n"
                    + body
                )
                sock.disconnectFromHost()
                if result is not None:
                    server.close()
                    args["code"] = result
                    QTimer.singleShot(70, d, d.accept)

            sock.readyRead.connect(receive)
            QTimer.singleShot(5000, sock, sock.abort)
            if sock.bytesAvailable():
                receive()

        server.newConnection.connect(incoming)
        QTimer.singleShot(180000, d, d.reject)
        governance.check("network", address=url)
        require(QDesktopServices.openUrl(QUrl(url)), "Unable to open the sign-in page.")
        if not d.exec():
            return None
        require(args.get("code"), "Sign-in was declined.")
    finally:
        server.close()
        d.deleteLater()
    result = S.work(
        w,
        "_access",
        dict(request=args, provider=a["provider"], operation=key),
        title="Connect storage",
    )
    return result[1].decode("ascii") if result else None
