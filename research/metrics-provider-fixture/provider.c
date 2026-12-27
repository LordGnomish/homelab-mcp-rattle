#define _POSIX_C_SOURCE 200809L
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <poll.h>
#include <fcntl.h>
#include <unistd.h>
#include <time.h>
#include <errno.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <strings.h>
/* Test-only singleton state, single-threaded stdio process. No caller address,
 * path, token, body or method input. Absolute monotonic 2s budget. */
#define PORT 39073
#define BODY 65536u
#define HEAD 8192u
static unsigned char raw[BODY+HEAD+1];
static uint32_t offset, length;
static int64_t now_ms(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))return -1;return (int64_t)t.tv_sec*1000+t.tv_nsec/1000000;}
static int wait_fd(int fd,short events,int64_t deadline){for(;;){int64_t t=now_ms();if(t<0||t>=deadline)return 0;struct pollfd p={fd,events,0};int r=poll(&p,1,(int)(deadline-t));if(r<0&&errno==EINTR)continue;return r>0&&((p.revents&events)||(p.revents&POLLHUP));}}
static const unsigned char *crlf(const unsigned char *p,const unsigned char *e){for(;p<e && (size_t)(e-p)>=2;p++)if(p[0]=='\r'&&p[1]=='\n')return p;return NULL;}
static int eq(const unsigned char *s,size_t n,const char *lit){return n==strlen(lit)&&strncasecmp((const char*)s,lit,n)==0;}
uint32_t cave_metrics_fixture_fetch(void){
 offset=length=0;memset(raw,0,sizeof(raw));int fd=-1;uint32_t result=0;
 int64_t start=now_ms();if(start<0)return 0;int64_t deadline=start+2000;
 fd=socket(AF_INET,SOCK_STREAM|SOCK_CLOEXEC|SOCK_NONBLOCK,0);if(fd<0)goto done;
 struct sockaddr_in addr;memset(&addr,0,sizeof(addr));addr.sin_family=AF_INET;addr.sin_port=htons(PORT);addr.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
 if(connect(fd,(struct sockaddr*)&addr,sizeof(addr))<0){if(errno!=EINPROGRESS||!wait_fd(fd,POLLOUT,deadline))goto done;int err=0;socklen_t n=sizeof(err);if(getsockopt(fd,SOL_SOCKET,SO_ERROR,&err,&n)||err)goto done;}
 static const char request[]="GET /api/v1/label/__name__/values HTTP/1.1\r\nHost: 127.0.0.1:39073\r\nAccept: application/json\r\nConnection: close\r\n\r\n";
 size_t sent=0,used=0;while(sent<sizeof(request)-1){if(!wait_fd(fd,POLLOUT,deadline))goto done;ssize_t n=send(fd,request+sent,sizeof(request)-1-sent,MSG_NOSIGNAL);if(n<0&&(errno==EAGAIN||errno==EINTR))continue;if(n<=0)goto done;sent+=(size_t)n;}
 for(;;){if(!wait_fd(fd,POLLIN,deadline)||used>=sizeof(raw))goto done;ssize_t n=recv(fd,raw+used,sizeof(raw)-used,0);if(n<0&&(errno==EAGAIN||errno==EINTR))continue;if(n<0)goto done;if(!n)break;used+=(size_t)n;}
 const unsigned char *p=raw,*end=raw+used,*line=crlf(p,end);if(!line||line-p<12||memcmp(p,"HTTP/1.1 200",12)||(line-p>12&&p[12]!=' '))goto done;
 p=line+2;size_t declared=0;int cl=0,ct=0,connection=0;
 for(;;){if((size_t)(p-raw)>HEAD)goto done;line=crlf(p,end);if(!line)goto done;if(line==p){p+=2;break;}const unsigned char *colon=memchr(p,':',(size_t)(line-p));if(!colon||colon==p)goto done;
  for(const unsigned char *q=p;q<colon;q++)if(!((*q>='A'&&*q<='Z')||(*q>='a'&&*q<='z')||(*q>='0'&&*q<='9')||*q=='-'))goto done;
  const unsigned char *value=colon+1,*v_end=line;while(value<v_end&&(*value==' '||*value=='\t'))value++;while(v_end>value&&(v_end[-1]==' '||v_end[-1]=='\t'))v_end--;
  for(const unsigned char *q=value;q<v_end;q++)if(*q<32||*q>126)goto done;
  size_t kn=(size_t)(colon-p),vn=(size_t)(v_end-value);
  if(eq(p,kn,"Content-Length")){if(cl++||!vn)goto done;for(const unsigned char *q=value;q<v_end;q++){if(*q<'0'||*q>'9'||declared>(BODY-(size_t)(*q-'0'))/10)goto done;declared=declared*10+(size_t)(*q-'0');}}
  else if(eq(p,kn,"Content-Type")){if(ct++||!eq(value,vn,"application/json"))goto done;}
  else if(eq(p,kn,"Connection")){if(connection++||!eq(value,vn,"close"))goto done;}
  else if(eq(p,kn,"Transfer-Encoding")||eq(p,kn,"Content-Encoding")||eq(p,kn,"Location"))goto done;
  p=line+2;
 }
 if((size_t)(p-raw)>HEAD||cl!=1||ct!=1||connection!=1||!declared||declared!=(size_t)(end-p))goto done;
 offset=(uint32_t)(p-raw);length=(uint32_t)declared;result=length;
 done: if(fd>=0)close(fd);if(!result){offset=length=0;memset(raw,0,sizeof(raw));}return result;
}
uint32_t cave_metrics_fixture_byte(uint32_t index){return index<length?(uint32_t)raw[offset+index]:256u;}
