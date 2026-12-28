/* Isolated memory BIO fixture. OpenSSL cryptography only; no custom crypto.
 * Classical synthetic certificates authenticate the peers; PQ hybrid KEX only.
 * No socket, external endpoint, real credential, or app data until both peers pass. */
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <openssl/ssl.h>
#include <openssl/x509v3.h>
#if OPENSSL_VERSION_NUMBER < 0x30500000L
#error OpenSSL 3.5 or newer required
#endif
#define HYBRID "X25519MLKEM768"
#define SERVICE "service.test"
#define AGENT "agent.test"

static int peer_admit(SSL *ssl,const char *expected){
 if(!ssl||!SSL_is_init_finished(ssl)||SSL_version(ssl)!=TLS1_3_VERSION)return 0;
 const char *group=SSL_get0_group_name(ssl);
 if(!group||strcasecmp(group,HYBRID))return 0;
 if(!(SSL_get_verify_mode(ssl)&SSL_VERIFY_PEER)||SSL_get_verify_result(ssl)!=X509_V_OK)return 0;
 X509 *cert=SSL_get1_peer_certificate(ssl);
 if(!cert)return 0;
 int ok=X509_check_host(cert,expected,0,X509_CHECK_FLAG_NO_WILDCARDS|X509_CHECK_FLAG_NEVER_CHECK_SUBJECT,NULL)==1;
 X509_free(cert);return ok;
}
static SSL_CTX *ctx_new(int server,const char *groups,int tls12,const char *cert,const char *key,const char *ca,int verify){
 SSL_CTX *ctx=SSL_CTX_new(TLS_method());if(!ctx)return NULL;
 int v=tls12?TLS1_2_VERSION:TLS1_3_VERSION;
 if(!SSL_CTX_set_min_proto_version(ctx,v)||!SSL_CTX_set_max_proto_version(ctx,v)||!SSL_CTX_set1_groups_list(ctx,groups))goto bad;
 if(cert&&(!SSL_CTX_use_certificate_chain_file(ctx,cert)||!SSL_CTX_use_PrivateKey_file(ctx,key,SSL_FILETYPE_PEM)||!SSL_CTX_check_private_key(ctx)))goto bad;
 if(!SSL_CTX_load_verify_locations(ctx,ca,NULL))goto bad;
 SSL_CTX_set_verify(ctx,verify?(SSL_VERIFY_PEER|(server?SSL_VERIFY_FAIL_IF_NO_PEER_CERT:0)):SSL_VERIFY_NONE,NULL);
 if(!SSL_CTX_set_num_tickets(ctx,0))goto bad;
 return ctx;
 bad: SSL_CTX_free(ctx);return NULL;
}
static int step(SSL *ssl,int *fail){
 if(SSL_is_init_finished(ssl))return 1;
 int r=SSL_do_handshake(ssl);
 if(r==1)return 1;
 int e=SSL_get_error(ssl,r);
 if(e!=SSL_ERROR_WANT_READ&&e!=SSL_ERROR_WANT_WRITE)*fail=1;
 return 0;
}
static int run(const char *name,const char *cg,const char *sg,int tls12,const char *server_cert,const char *server_key,const char *client_cert,const char *client_key,const char *client_ca,int client_verify,int want_hs,int want_admit){
 SSL_CTX *cc=NULL,*sc=NULL;SSL *c=NULL,*s=NULL;BIO *cb=NULL,*sb=NULL;
 int dc=0,ds=0,cf=0,sf=0,hs=0,admit=0,data_ok=0,setup=0;
 cc=ctx_new(0,cg,0,client_cert,client_key,client_ca,client_verify);
 sc=ctx_new(1,sg,tls12,server_cert,server_key,"ca.crt",1);
 if(!cc||!sc||!(c=SSL_new(cc))||!(s=SSL_new(sc))||BIO_new_bio_pair(&cb,0,&sb,0)!=1)goto out;
 if(!SSL_set_tlsext_host_name(c,SERVICE))goto out;
 SSL_set_hostflags(c,X509_CHECK_FLAG_NO_WILDCARDS|X509_CHECK_FLAG_NEVER_CHECK_SUBJECT);
 if(client_verify&&!SSL_set1_host(c,SERVICE))goto out;
 SSL_set_bio(c,cb,cb);SSL_set_bio(s,sb,sb);cb=sb=NULL;
 SSL_set_connect_state(c);SSL_set_accept_state(s);
 setup=1;
 for(int i=0;i<64&&!(dc&&ds)&&!cf&&!sf;++i){if(!dc)dc=step(c,&cf);if(!ds)ds=step(s,&sf);}
 hs=dc&&ds;
 admit=hs&&peer_admit(c,SERVICE)&&peer_admit(s,AGENT);
 if(admit){
  static const char payload[]="gated";
  char received[sizeof payload];
  int rc=SSL_write(c,payload,(int)sizeof payload);
  if(rc==(int)sizeof payload){for(int i=0;i<64;++i){int n=SSL_read(s,received,(int)sizeof received);
   if(n==(int)sizeof payload&&!memcmp(payload,received,sizeof payload)){data_ok=1;break;}
   if(n<=0&&SSL_get_error(s,n)!=SSL_ERROR_WANT_READ&&SSL_get_error(s,n)!=SSL_ERROR_WANT_WRITE)break;
  }}
 }
 out:;
 const char *group=dc&&c?SSL_get0_group_name(c):NULL;
 int ok=setup&&hs==want_hs&&admit==want_admit&&data_ok==want_admit;
 printf("%-24s hs=%d admit=%d data=%d group=%s %s\n",name,hs,admit,data_ok,group?group:"-",ok?"PASS":"FAIL");
 SSL_free(c);SSL_free(s);BIO_free(cb);BIO_free(sb);SSL_CTX_free(cc);SSL_CTX_free(sc);
 return ok;
}
int main(void){
 printf("provider=%s; classical fixture certs; no PQ signature claim\n",OpenSSL_version(OPENSSL_VERSION));
 int ok=1;
 #define RUN(n,cg,sg,t,sc,sk,ac,ak,ca,v,h,a) ok&=run(n,cg,sg,t,sc,sk,ac,ak,ca,v,h,a)
 RUN("strict hybrid mTLS",HYBRID,HYBRID,0,"service.crt","service.key","agent.crt","agent.key","ca.crt",1,1,1);
 RUN("classical-only server",HYBRID,"X25519",0,"service.crt","service.key","agent.crt","agent.key","ca.crt",1,0,0);
 RUN("TLS1.2-only server",HYBRID,"X25519",1,"service.crt","service.key","agent.crt","agent.key","ca.crt",1,0,0);
 RUN("wrong server SAN",HYBRID,HYBRID,0,"wrong.crt","wrong.key","agent.crt","agent.key","ca.crt",1,0,0);
 RUN("wrong CA",HYBRID,HYBRID,0,"service.crt","service.key","agent.crt","agent.key","other-ca.crt",1,0,0);
 RUN("missing client cert",HYBRID,HYBRID,0,"service.crt","service.key",NULL,NULL,"ca.crt",1,0,0);
 RUN("wrong client SAN",HYBRID,HYBRID,0,"service.crt","service.key","wrong-agent.crt","wrong-agent.key","ca.crt",1,1,0);
 RUN("verification disabled",HYBRID,HYBRID,0,"service.crt","service.key","agent.crt","agent.key","ca.crt",0,1,0);
 RUN("classical compatibility","X25519","X25519",0,"service.crt","service.key","agent.crt","agent.key","ca.crt",1,1,0);
 #undef RUN
 puts(ok?"PQC_KEX_FIXTURE_9_OF_9_PASS":"PQC_KEX_FIXTURE_FAIL");
 return ok?0:1;
}
