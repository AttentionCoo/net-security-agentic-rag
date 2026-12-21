// 清理此前同源安装的旧版应用缓存，问答与个人文档不进入服务工作线程。
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.delete('stroke-cdss-web-v3').then(() => self.registration.unregister()),
  )
})
