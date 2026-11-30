"""Replay the fixed SQL connection metadata probe with fictional outcomes."""

import argparse
import json
import re
import time

METADATA_SQL = (
    "SELECT CONVERT(nvarchar(128), SERVERPROPERTY('ServerName')) AS ServerInstance, "
    "DB_NAME() AS CurrentDatabase, "
    "CONVERT(nvarchar(40), CONNECTIONPROPERTY('auth_scheme')) AS Authentication, "
    "CONVERT(varchar(48), CONNECTIONPROPERTY('local_net_address')) AS ServerIP, "
    "CONVERT(int, CONNECTIONPROPERTY('local_tcp_port')) AS ServerTCPPort"
)


def transport_options(certificate_hostname: str | None = None) -> dict[str, object]:
    """Describe the encrypted transport settings without credentials."""
    if certificate_hostname is not None and not re.fullmatch(
        r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", certificate_hostname
    ):
        raise ValueError("Certificate hostname must be a verified DNS name")
    return {
        "encrypt": "mandatory",
        "trust_server_certificate": False,
        "certificate_validation": True,
        "certificate_hostname": certificate_hostname,
    }


def odbc_value(value: str) -> str:
    if not value or any(char in value for char in "\r\n\x00"):
        raise ValueError("Connection identifiers must be nonempty single-line strings")
    return "{" + value.replace("}", "}}") + "}"


def connection_string(
    server: str,
    database: str,
    *,
    auth: str = "windows",
    username: str | None = None,
    password: str | None = None,
    certificate_hostname: str | None = None,
) -> str:
    transport_options(certificate_hostname)
    settings = (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={odbc_value(server)};DATABASE={odbc_value(database)};"
        "Encrypt=yes;TrustServerCertificate=no;"
        "ApplicationIntent=ReadOnly;APP=Offline_SQL_Probe_Replay;"
    )
    if certificate_hostname is not None:
        settings += f"HostnameInCertificate={odbc_value(certificate_hostname)};"
    if auth == "windows":
        if username is not None or password is not None:
            raise ValueError("Windows authentication must not receive SQL credentials")
        return settings + "Trusted_Connection=yes;"
    if auth == "sql":
        if not username or not password:
            raise ValueError("SQL authentication requires a local username and password prompt")
        return settings + f"Trusted_Connection=no;UID={odbc_value(username)};PWD={odbc_value(password)};"
    raise ValueError("Authentication must be windows or sql")


def safe_error(error: Exception) -> dict[str, str]:
    """Return an allowlisted diagnostic; driver text can contain login details."""
    raw_state = error.args[0] if error.args else ""
    sqlstate = raw_state if isinstance(raw_state, str) and re.fullmatch(r"[A-Z0-9]{5}", raw_state) else "UNKNOWN"
    message = str(error).casefold()
    if "no credentials are available" in message:
        category = "windows_security_context"
        guidance = "Use your normal Windows terminal. The recorded security context could not initialize the connection."
    elif any(word in message for word in ("certificate", "ssl provider", "encryption", "tls")):
        category = "tls_validation"
        # Native Schannel codes can survive localization of the driver text.
        # Keep native codes and raw messages internal. Return an advisory label.
        native_codes = {
            (int(token, 16) if token.startswith("0x") else int(token)) & 0xFFFFFFFF
            for token in re.findall(
                r"(?<![a-z0-9_])(?:0x[0-9a-f]{8}|-?\d{10})(?![a-z0-9_])", message
            )
        }
        if 0x80090322 in native_codes or any(phrase in message for phrase in (
            "target principal name is incorrect", "sec_e_wrong_principal",
            "subject name does not match host name", "hostname mismatch",
            "host name mismatch", "certificate name mismatch",
        )):
            reason = "certificate_hostname_mismatch"
            guidance = "Verify the expected server hostname with the database administrator and use the verified DNS name in your client."
        elif 0x80090325 in native_codes or any(phrase in message for phrase in (
            "authority that is not trusted", "sec_e_untrusted_root",
            "unable to get local issuer certificate", "self-signed certificate",
            "self signed certificate", "untrusted certificate chain",
        )):
            reason = "untrusted_certificate_chain"
            guidance = "Have the database or workstation administrator verify the server certificate chain and provision its approved issuing CA certificates through the normal trust process."
        elif 0x80090328 in native_codes or any(phrase in message for phrase in (
            "certificate has expired", "certificate expired", "sec_e_cert_expired",
        )):
            reason = "certificate_expired"
            guidance = "Have the database administrator verify certificate validity and renewal, and confirm that the workstation clock is correct."
        elif native_codes & {0x80090302, 0x80090326, 0x80090331} or any(phrase in message for phrase in (
            "handshake failure", "handshake failed", "unsupported protocol",
            "protocol version", "no protocols available", "no shared cipher",
            "do not possess a common algorithm", "sec_e_algorithm_mismatch",
            "sec_e_illegal_message", "sec_e_unsupported_function",
        )):
            reason = "protocol_or_handshake"
            guidance = "Have the database or workstation administrator check supported TLS protocols, cipher compatibility, and server handshake logs."
        else:
            reason = "unknown_tls_error"
            guidance = "Use the verified server hostname and trusted certificate chain. The saved diagnostic did not identify a specific TLS cause."
        guidance += " Encryption remains enabled in the recommended configuration. Review the client transport settings."
        return {"sqlstate": sqlstate, "category": category, "reason": reason, "guidance": guidance}
    elif sqlstate == "28000" or "login failed" in message:
        category = "authentication"
        guidance = "Verify the approved SQL login locally."
    elif sqlstate.startswith("08") or "timeout" in message:
        category = "connectivity"
        guidance = "Verify the TCP endpoint, port, network access, and server availability."
    elif sqlstate in {"IM002", "IM003"}:
        category = "driver"
        guidance = "Check that ODBC Driver 18 for SQL Server is available to this Python installation."
    else:
        category = "database_error"
        guidance = "Inspect the original error in your local SQL client."
    return {"sqlstate": sqlstate, "category": category, "guidance": guidance}


def probe(
    driver,
    server: str,
    database: str,
    timeout: int = 10,
    *,
    auth: str = "windows",
    username: str | None = None,
    password: str | None = None,
    certificate_hostname: str | None = None,
    monotonic=time.monotonic,
) -> dict[str, object]:
    if not 1 <= timeout <= 30:
        raise ValueError("Timeout must be between 1 and 30 seconds")
    settings = connection_string(
        server, database, auth=auth, username=username, password=password,
        certificate_hostname=certificate_hostname,
    )
    started = monotonic()
    connection = None
    result: dict[str, object] = {
        "requested_server": server,
        "requested_database": database,
        "authentication_attempt": auth,
        "encrypted": True,
        "certificate_validation": True,
        "requested_transport": transport_options(certificate_hostname),
    }
    try:
        # These are client read-only settings, not a replacement for restricted
        # database permissions. This probe executes only METADATA_SQL above.
        connection = driver.connect(
            settings, timeout=timeout, readonly=True, autocommit=True
        )
        connection.timeout = timeout
        cursor = connection.cursor()
        row = cursor.execute(METADATA_SQL).fetchone()
        if row is None:
            result.update(status="metadata_missing", guidance="The fixed metadata query returned no row.")
        else:
            result.update(
                status="connected", server=row[0], database=row[1],
                authentication=row[2], server_ip=row[3], server_tcp_port=row[4],
            )
    except driver.Error as error:
        result.update(status="connection_failed", **safe_error(error))
    finally:
        if connection is not None:
            try:
                connection.close()
            except driver.Error as error:
                if result.get("status") == "connected":
                    result.update(status="close_failed", **safe_error(error))
                else:
                    result["cleanup_error"] = safe_error(error)
    result["elapsed_seconds"] = round(monotonic() - started, 3)
    return result


SCENARIOS = ("connected", "missing-metadata", "close-failed", "primary-and-close-failed", "connect-failed")


class ReplayDriverError(Exception):
    """A fictional driver failure."""


class ReplayDriver:
    Error = ReplayDriverError

    def __init__(self, scenario: str):
        self.scenario = scenario
        self.actions = []

    def connect(self, _settings, *, timeout, readonly, autocommit):
        self.actions.append({"action": "connect", "timeout": timeout, "readonly": readonly, "autocommit": autocommit})
        if self.scenario == "connect-failed":
            raise self.Error("08001", "Fictional endpoint failure for PRIVATE-LOGIN-MARKER")
        return ReplayConnection(self.scenario, self.actions)


class ReplayConnection:
    def __init__(self, scenario: str, actions: list):
        self.scenario = scenario
        self.actions = actions
        self.timeout = None

    def cursor(self):
        self.actions.append({"action": "cursor", "timeout": self.timeout})
        if self.scenario == "primary-and-close-failed":
            raise ReplayDriverError("28000", "Login failed for PRIVATE-LOGIN-MARKER")
        return self

    def execute(self, statement):
        if statement != METADATA_SQL:
            raise AssertionError("The probe must issue only its fixed metadata query")
        self.actions.append({"action": "execute_metadata"})
        return self

    def fetchone(self):
        self.actions.append({"action": "fetchone"})
        if self.scenario == "missing-metadata":
            return None
        return ("DEMO-SERVER", "ExampleDB", "SQL", "192.0.2.10", 3433)

    def close(self):
        self.actions.append({"action": "close"})
        if self.scenario in ("close-failed", "primary-and-close-failed"):
            raise ReplayDriverError("08003", "Connection closed for PRIVATE-LOGIN-MARKER")


def replay(scenario: str) -> dict[str, object]:
    if scenario not in SCENARIOS:
        raise ValueError("unknown scenario")
    driver = ReplayDriver(scenario)
    result = probe(
        driver, "tcp:example.invalid,3433", "ExampleDB", auth="sql",
        username="PRIVATE-LOGIN-MARKER", password="PRIVATE-PASSWORD-MARKER",
        monotonic=lambda: 0.0,
    )
    return {"mode": "offline_replay", "scenario": scenario, "result": result, "actions": driver.actions}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    args = parser.parse_args()
    print(json.dumps(replay(args.scenario), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
