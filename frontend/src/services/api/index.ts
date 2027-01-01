import { resolveApiBase, API_BASE, apiClient } from './client';
import { chatApi } from './chat';
import { voiceApi } from './voice';
import { computerUseApi } from './computerUse';
import { devicesApi } from './devices';
import { mcpApi } from './mcp';
import { automationApi } from './automation';
import { systemApi } from './system';
import { safetyApi } from './safety';
import { personalizationApi } from './personalization';
import { visionApi } from './vision';
import { documentsApi } from './documents';
import { browserApi } from './browser';
import { creativeApi } from './creative';
import { androidApi } from './android';
import { proactiveApi } from './proactive';
import { remoteApi } from './remote';
import { hudOverlayApi } from './hudOverlay';
import { undoApi } from './undo';
import { clapApi } from './clap';
import { pluginsApi } from './plugins';

export { resolveApiBase, API_BASE, apiClient };
export { chatApi } from './chat';
export { voiceApi } from './voice';
export { computerUseApi } from './computerUse';
export { devicesApi } from './devices';
export { mcpApi } from './mcp';
export { automationApi } from './automation';
export { systemApi } from './system';
export { safetyApi } from './safety';
export { settingsApi } from './settings';
export { personalizationApi } from './personalization';
export { visionApi } from './vision';
export { documentsApi } from './documents';
export { browserApi } from './browser';
export { creativeApi } from './creative';
export { androidApi } from './android';
export { proactiveApi } from './proactive';
export { remoteApi } from './remote';
export { hudOverlayApi } from './hudOverlay';
export { undoApi } from './undo';
export { clapApi } from './clap';
export { pluginsApi } from './plugins';

export const api = {
  // System Health & Liveness
  getHealth: systemApi.getHealth,
  getReady: systemApi.getReady,

  // Identity & Assistant Name Management
  getIdentity: personalizationApi.getIdentity,
  updateIdentity: personalizationApi.updateIdentity,
  requestNameChange: personalizationApi.requestNameChange,
  confirmPendingAction: personalizationApi.confirmPendingAction,
  cancelPendingConfirmation: personalizationApi.cancelPendingConfirmation,
  addAlias: personalizationApi.addAlias,
  removeAlias: personalizationApi.removeAlias,

  // Chat & Session Context
  sendMessage: chatApi.sendMessage,
  sendMessageStream: chatApi.sendMessageStream,
  resetChat: chatApi.resetChat,

  // Laptop Agent & System Control
  getLaptopStatus: devicesApi.getLaptopStatus,
  listLaptopTools: devicesApi.listLaptopTools,
  executeLaptopTool: devicesApi.executeLaptopTool,

  // Voice Pipeline & Speech Synthesis
  getVoiceStatus: voiceApi.getVoiceStatus,
  getVoiceConfig: voiceApi.getVoiceConfig,
  updateVoiceConfig: voiceApi.updateVoiceConfig,
  startVoice: voiceApi.startVoice,
  stopVoice: voiceApi.stopVoice,
  synthesizeSpeech: voiceApi.synthesizeSpeech,
  transcribeAudio: voiceApi.transcribeAudio,

  // Unified Device Ecosystem
  listDevices: devicesApi.listDevices,

  // Conversational Computer-Use Agent
  getComputerUseStatus: computerUseApi.getComputerUseStatus,
  getComputerUseWelcome: computerUseApi.getComputerUseWelcome,
  runComputerUseGoal: computerUseApi.runComputerUseGoal,
  runComputerUseStream: computerUseApi.runComputerUseStream,
  steerComputerUse: computerUseApi.steerComputerUse,
  stopComputerUse: computerUseApi.stopComputerUse,
  observeScreenState: computerUseApi.observeScreenState,
  executeDirectAction: computerUseApi.executeDirectAction,
  getWelcomeGreeting: computerUseApi.getWelcomeGreeting,

  // User Profile
  getProfile: personalizationApi.getProfile,
  setupProfile: personalizationApi.setupProfile,

  // Laptop Awareness & Telemetry
  getLaptopAwareness: systemApi.getLaptopAwareness,
  scanLaptopAwareness: systemApi.scanLaptopAwareness,
  getLiveTelemetry: systemApi.getLiveTelemetry,
  getActiveWindow: systemApi.getActiveWindow,

  // Permissions Guardrails
  getPermissions: safetyApi.getPermissions,
  setPermissionMode: safetyApi.setPermissionMode,
  setPermissionsBatch: safetyApi.setPermissionsBatch,
  grantPermission: safetyApi.grantPermission,
  revokePermission: safetyApi.revokePermission,
  resetPermissions: safetyApi.resetPermissions,

  // Agent Planning & Task Management
  listTasks: safetyApi.listTasks,
  getTaskDetails: safetyApi.getTaskDetails,
  cancelTask: safetyApi.cancelTask,
  purgeFinishedTasks: safetyApi.purgeFinishedTasks,
  emergencyStopTasks: safetyApi.emergencyStopTasks,
  updateTaskPermission: safetyApi.updateTaskPermission,
  classifyTask: safetyApi.classifyTask,

  // User Knowledge & Rules Hub
  getUserHub: personalizationApi.getUserHub,
  setUserKnowledgeItem: personalizationApi.setUserKnowledgeItem,
  deleteUserKnowledgeItem: personalizationApi.deleteUserKnowledgeItem,
  addReminder: personalizationApi.addReminder,
  addOneTimeReminder: personalizationApi.addOneTimeReminder,
  completeAndRemoveReminder: personalizationApi.completeAndRemoveReminder,
  dismissOneTimeReminder: personalizationApi.dismissOneTimeReminder,
  addOrUpdateStandingRule: personalizationApi.addOrUpdateStandingRule,
  setStandingRule: personalizationApi.setStandingRule,
  toggleStandingRule: personalizationApi.toggleStandingRule,
  deleteStandingRule: personalizationApi.deleteStandingRule,

  // Model Context Protocol (MCP) Endpoints
  getMcpServers: mcpApi.getMcpServers,
  toggleMcpServer: mcpApi.toggleMcpServer,
  pingMcpServer: mcpApi.pingMcpServer,
  saveMcpServer: mcpApi.saveMcpServer,
  deleteMcpServer: mcpApi.deleteMcpServer,
  resetMcpServers: mcpApi.resetMcpServers,

  // Automation Routines Endpoints
  getAutomationRoutines: automationApi.getAutomationRoutines,
  runAutomationRoutine: automationApi.runAutomationRoutine,
  toggleAutomationRoutine: automationApi.toggleAutomationRoutine,

  // Storage & Maintenance Endpoints
  getStorageStats: systemApi.getStorageStats,
  cleanStorage: systemApi.cleanStorage,
  wipeUserKnowledge: systemApi.wipeUserKnowledge,
  factoryReset: systemApi.factoryReset,

  // Notifications & Webhook Endpoints
  testWebhook: personalizationApi.testWebhook,
  getNotificationHistory: personalizationApi.getNotificationHistory,
  clearNotificationHistory: personalizationApi.clearNotificationHistory,

  // Personalization Endpoints
  getPersonalization: personalizationApi.getPersonalization,
  updatePersonalization: personalizationApi.updatePersonalization,

  // Safety Guardrails Endpoints
  getSafetySettings: safetyApi.getSafetySettings,
  updateSafetySettings: safetyApi.updateSafetySettings,

  // Camera Vision Studio Endpoints
  getCameraStatus: visionApi.getCameraStatus,
  analyzeCameraFrame: visionApi.analyzeCameraFrame,
  askCameraVision: visionApi.askCameraVision,
  resetCameraTracker: visionApi.resetCameraTracker,

  // Document & Office AI Studio Endpoints
  getDocumentStatus: documentsApi.getDocumentStatus,
  readUploadedDocument: documentsApi.readUploadedDocument,
  readDocumentByPath: documentsApi.readDocumentByPath,
  aiProcessDocument: documentsApi.aiProcessDocument,
  compareDocuments: documentsApi.compareDocuments,
  createOfficeDocument: documentsApi.createOfficeDocument,
  convertDocument: documentsApi.convertDocument,
  downloadDocument: documentsApi.downloadDocument,

  // Smart Browser & Deep Web Research Endpoints
  getBrowserStatus: browserApi.getBrowserStatus,
  navigateBrowser: browserApi.navigateBrowser,
  searchBrowser: browserApi.searchBrowser,
  clickBrowser: browserApi.clickBrowser,
  typeBrowser: browserApi.typeBrowser,
  scrollBrowser: browserApi.scrollBrowser,
  goBackBrowser: browserApi.goBackBrowser,
  goForwardBrowser: browserApi.goForwardBrowser,
  reloadBrowser: browserApi.reloadBrowser,
  closeBrowser: browserApi.closeBrowser,
  getBrowserScreenshot: browserApi.getBrowserScreenshot,
  readBrowserContent: browserApi.readBrowserContent,
  summarizeBrowserPage: browserApi.summarizeBrowserPage,
  manageBrowserTabs: browserApi.manageBrowserTabs,
  executeResearchAsync: browserApi.executeResearchAsync,
  getResearchStatus: browserApi.getResearchStatus,
  getResearchHistory: browserApi.getResearchHistory,
  deleteResearchHistory: browserApi.deleteResearchHistory,

  // 3D Arc Reactor & Creative Studio Endpoints
  getCreativeStatus: creativeApi.getCreativeStatus,
  generate3DMesh: creativeApi.generate3DMesh,
  convert3DMesh: creativeApi.convert3DMesh,
  generateBlenderScript: creativeApi.generateBlenderScript,
  generateAIImage: creativeApi.generateAIImage,
  editImage: creativeApi.editImage,
  fetchCreativeAssetBlob: creativeApi.fetchAssetBlob,
  downloadCreativeAsset: creativeApi.downloadAsset,

  // Android ADB Phone Control Endpoints
  getAndroidStatus: androidApi.getAndroidStatus,
  connectAndroidWifi: androidApi.connectAndroidWifi,
  disconnectAndroid: androidApi.disconnectAndroid,
  enableAndroidTcpip: androidApi.enableAndroidTcpip,
  getAndroidTelemetry: androidApi.getAndroidTelemetry,
  getAndroidScreenshot: androidApi.getAndroidScreenshot,
  tapAndroid: androidApi.tapAndroid,
  sendAndroidKey: androidApi.sendAndroidKey,
  sendAndroidText: androidApi.sendAndroidText,
  launchAndroidApp: androidApi.launchAndroidApp,
  openAndroidUrl: androidApi.openAndroidUrl,
  pushAndroidFile: androidApi.pushAndroidFile,

  // Proactive Worker Daemon Endpoints
  getProactiveStatus: proactiveApi.getProactiveStatus,
  getProactiveAlerts: proactiveApi.getProactiveAlerts,
  ackProactiveAlerts: proactiveApi.ackProactiveAlerts,
  triggerProactiveCheckNow: proactiveApi.triggerProactiveCheckNow,
  getProactiveConfig: proactiveApi.getProactiveConfig,
  updateProactiveConfig: proactiveApi.updateProactiveConfig,
  snoozeProactiveCheckins: proactiveApi.snoozeProactiveCheckins,
  triggerSmartCheckinNow: proactiveApi.triggerSmartCheckinNow,
  recordProactiveActivity: proactiveApi.recordProactiveActivity,

  // Phone Remote Control LAN Server Endpoints
  getRemoteStatus: remoteApi.getRemoteStatus,
  startRemoteServer: remoteApi.startRemoteServer,
  stopRemoteServer: remoteApi.stopRemoteServer,
  rotateRemoteKey: remoteApi.rotateRemoteKey,

  // In-Cockpit HUD Overlay Endpoints
  getHudOverlay: hudOverlayApi.getHudOverlay,
  dismissHudOverlay: hudOverlayApi.dismissHudOverlay,
  showNewsOverlay: hudOverlayApi.showNewsOverlay,
  showVideoOverlay: hudOverlayApi.showVideoOverlay,
  showQuizOverlay: hudOverlayApi.showQuizOverlay,
  showContentOverlay: hudOverlayApi.showContentOverlay,
  submitHudQuizResult: hudOverlayApi.submitHudQuizResult,

  // Universal Undo Stack Endpoints
  getUndoHistory: undoApi.getHistory,
  undoLastAction: undoApi.undoLast,
  clearUndoHistory: undoApi.clearHistory,

  // Opt-In Clap-to-Launch Endpoints (OFF by default)
  getClapStatus: clapApi.getStatus,
  startClapDaemon: clapApi.start,
  stopClapDaemon: clapApi.stop,
  updateClapConfig: clapApi.updateConfig,
  testClapTrigger: clapApi.testTrigger,

  // Hot-Drop Plugin Engine Endpoints
  listPlugins: pluginsApi.listPlugins,
  reloadPlugins: pluginsApi.reloadPlugins,
  togglePlugin: pluginsApi.togglePlugin,
  createPlugin: pluginsApi.createPlugin,
  deletePlugin: pluginsApi.deletePlugin,
};

export default api;
