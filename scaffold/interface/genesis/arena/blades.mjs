// The depth/ID pass uses exactly the same wind and footstep deformation as
// the colored blades, including their per-instance roots and flowers.
import {NOISE} from './noise.mjs'

export const bladePosition = /* glsl */`
uniform float uTime;
uniform vec4 uTread[4];
${NOISE}
vec3 bladePoint(vec4 root, vec3 tuft, float h) {
 float c=cos(tuft.x*6.283),s=sin(tuft.x*6.283);vec3 p=position;p.y*=root.w*.74*smoothstep(.6,2.6,distance(root.xyz,cameraPosition));p.xz=mat2(c,s,-s,c)*p.xz*(.8+tuft.y);
 float gust=vnoise(root.xz*.09+uTime*vec2(.55,.3))*1.5-.4+sin(uTime*2.3+root.x*1.7+root.z)*.12;p.xz+=vec2(.8,.45)*gust*h*h*root.w*.55;
 for(int i=0;i<4;i++){vec2 away=root.xz-uTread[i].xz;float l=length(away);float r=uTread[i].w;if(l<r){float f=(1.-l/r)*h;p.xz+=away/max(l,.01)*f*.8;p.y*=1.-f*.7;}}
 return root.xyz+p;
}
`
