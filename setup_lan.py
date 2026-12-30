"""Create a private certificate authority and an IP certificate for LAN access."""
import argparse
import ipaddress
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

root=Path(__file__).resolve().parent
local=root/".recording-deps"
if local.is_dir(): sys.path.insert(0,str(local))
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

parser=argparse.ArgumentParser()
parser.add_argument("ip",help="IPv4 address of the server laptop")
parser.add_argument("--replace",action="store_true",help="Replace existing certificates")
args=parser.parse_args()
ip=ipaddress.ip_address(args.ip)
if ip.version!=4: parser.error("Enter an IPv4 address")
folder=root/"data"/"lan-tls"
folder.mkdir(parents=True,exist_ok=True)
meta=folder/"address.txt"
if meta.exists() and not args.replace:
    if meta.read_text().strip()!=str(ip):
        raise SystemExit("The saved certificate uses another IP. Run setup_lan.py with --replace to create a new one.")
    if all((folder/n).exists() for n in ("ca.cer","server.pem","server-key.pem")):
        print("Using existing LAN certificate for",ip)
        raise SystemExit(0)
    raise SystemExit("Certificate files are incomplete. Run with --replace to recreate them.")

now=datetime.now(timezone.utc)
ca_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
ca_name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"WildlifeSafe LAN Authority")])
ca=(x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name)
    .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
    .not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=1825))
    .add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True)
    .add_extension(x509.KeyUsage(digital_signature=True,content_commitment=False,key_encipherment=False,
        data_encipherment=False,key_agreement=False,key_cert_sign=True,crl_sign=True,
        encipher_only=False,decipher_only=False),critical=True).sign(ca_key,hashes.SHA256()))
key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
cert=(x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,str(ip))]))
    .issuer_name(ca_name).public_key(key.public_key()).serial_number(x509.random_serial_number())
    .not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=365))
    .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
    .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip),x509.DNSName("localhost"),
                                               x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),critical=False)
    .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
    .sign(ca_key,hashes.SHA256()))
(folder/"ca.cer").write_bytes(ca.public_bytes(serialization.Encoding.DER))
(folder/"server.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
(folder/"server-key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
meta.write_text(str(ip))
print("Created LAN certificate for",ip)
print("Trust only ca.cer on each laptop. Keep server-key.pem private.")
