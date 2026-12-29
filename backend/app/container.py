"""Service dependency container for Cinephile OS."""
from __future__ import annotations

from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.services.agent_permission_manager import AgentPermissionManager
from app.services.analytics_service import AnalyticsService
from app.services.audio_service import AudioService
from app.services.auth_service import AuthService
from app.services.backup_service import BackupService
from app.services.cinephile_agent import CinephileAgent
from app.services.content_identification_service import ContentIdentificationService
from app.services.conversation_command_service import ConversationCommandService
from app.services.conversation_context_service import ConversationContextService
from app.services.conversation_state_service import ConversationStateService
from app.services.episode_tracking_service import EpisodeTrackingService
from app.services.excel_report_generator import ExcelReportGenerator
from app.services.history_manager import HistoryManager
from app.services.import_orchestrator import ImportOrchestrator
from app.services.library_manager import LibraryManager
from app.services.metadata_reconciler import MetadataReconciler
from app.services.metadata_provider_service import MetadataProviderService
from app.services.metadata_researcher import MetadataResearcher
from app.services.orbit_conversation_service import OrbitConversationService
from app.services.pdf_report_generator import PDFReportGenerator
from app.services.rate_limiter import RateLimiter
from app.services.recommendation_engine import RecommendationEngine
from app.services.relationship_engine import RelationshipEngine
from app.services.rewatch_manager import RewatchManager
from app.services.runtime_calculator import RuntimeCalculator
from app.services.season_detection_service import SeasonDetectionService
from app.services.speech_recognition_service import SpeechRecognitionService
from app.services.taste_analyzer import TasteAnalyzer
from app.services.title_resolution_service import TitleResolutionService
from app.services.title_resolver import TitleResolver
from app.services.voice_assistant import VoiceAssistant
from app.services.voice_session_service import VoiceSessionService
from app.services.wake_word_service import WakeWordService
from app.services.watch_status_service import WatchStatusService
from app.services.watchlist_service import WatchlistService
from app.services.watching_time_engine import WatchingTimeEngine
from app.services.ws_manager import WebSocketManager


class ServiceContainer:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.db = DatabaseManager(self.settings.database_url)
        self.db.init_db()
        self.rate_limiter = RateLimiter()
        self.auth = AuthService(self.db, self.settings, rate_limiter=self.rate_limiter)
        self.ws = WebSocketManager()

        self.resolver = TitleResolver(self.db)
        self.researcher = MetadataResearcher(self.settings)
        self.reconciler = MetadataReconciler(self.db)
        self.relationships = RelationshipEngine(self.db)
        self.runtime_calc = RuntimeCalculator(self.db)
        self.watching_time = WatchingTimeEngine(self.db)
        self.library = LibraryManager(self.db, self.reconciler)
        self.rewatch = RewatchManager(self.db)
        self.history = HistoryManager(self.db, self.rewatch, self.resolver)
        self.taste = TasteAnalyzer(self.db)
        self.metadata_provider = MetadataProviderService(self.settings, self.researcher)
        self.recommender = RecommendationEngine(self.db, self.taste, provider_svc=self.metadata_provider)
        self.importer = ImportOrchestrator(
            self.db, self.researcher, self.reconciler, self.library, self.history, self.resolver
        )
        self.pdf_gen = PDFReportGenerator(self.db, self.settings)
        self.excel_gen = ExcelReportGenerator(self.db, self.settings, self.watching_time)
        self.analytics = AnalyticsService(self.db)
        self.permissions = AgentPermissionManager(self.db)
        self.backup = BackupService(self.db, self.settings, self.researcher)
        self.audio = AudioService()
        self.wake_word = WakeWordService()
        self.speech = SpeechRecognitionService(self.db)
        self.title_resolution = TitleResolutionService(self.resolver, self.researcher, provider_svc=self.metadata_provider)
        self.content_id = ContentIdentificationService(self.researcher, provider_svc=self.metadata_provider)
        self.season_detection = SeasonDetectionService(self.researcher, provider_svc=self.metadata_provider)
        self.watchlist_service = WatchlistService(self.db, self.library, self.history, self.reconciler)
        self.watch_status = WatchStatusService(self.db, self.library, self.history)
        self.episode_tracking = EpisodeTrackingService(self.db, self.history)
        self.conv_state = ConversationStateService()
        self.conv_context = ConversationContextService(self.db)
        self.conv_commands = ConversationCommandService(self.conv_state, self.conv_context)
        self.orbit_conv = OrbitConversationService(
            title_res=self.title_resolution,
            identifier=self.content_id,
            season_det=self.season_detection,
            watchlist=self.watchlist_service,
            watch_status=self.watch_status,
            researcher=self.researcher,
            reconciler=self.reconciler,
            state_svc=self.conv_state,
            context_svc=self.conv_context,
            cmd_svc=self.conv_commands,
            provider_svc=self.metadata_provider,
        )
        self.voice = VoiceAssistant(
            audio_service=self.audio,
            wake_word_service=self.wake_word,
            speech_service=self.speech,
        )
        self.voice_session = VoiceSessionService(self.voice, self.conv_state)
        self.agent = CinephileAgent(
            db=self.db,
            settings=self.settings,
            permissions=self.permissions,
            library=self.library,
            history=self.history,
            rewatch=self.rewatch,
            analytics=self.analytics,
            taste=self.taste,
            recommender=self.recommender,
            importer=self.importer,
            pdf_gen=self.pdf_gen,
            runtime_calc=self.runtime_calc,
            resolver=self.resolver,
            backup=self.backup,
            excel_gen=self.excel_gen,
            watching_time=self.watching_time,
            voice=self.voice,
            orbit_conv=self.orbit_conv,
        )
        self.voice.agent_handler = self.agent.handle_message
