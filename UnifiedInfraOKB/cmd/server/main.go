// cmd/server OKB HTTP API 入口。
// 默认连接 MySQL okb；仅测试时显式选择 sqlite。
// 单机回环工作台无需登录；共享部署须配置治理身份。
package main

import (
	"context"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/netip"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/glebarez/sqlite"
	"gorm.io/driver/mysql"
	"gorm.io/gorm"
	"gorm.io/gorm/logger"

	"UnifiedInfraOKB/internal/handler"
	"UnifiedInfraOKB/internal/repository"
	"UnifiedInfraOKB/internal/service"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "okb-server:", err)
		os.Exit(1)
	}
}

func run() error {
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	return serve(ctx, os.Getenv, net.Listen, os.Stdout)
}

func reviewSettings(getenv func(string) string) (string, handler.ReviewAuth, error) {
	expert, expertToken := getenv("OKB_REVIEW_EXPERT_ACTOR"), getenv("OKB_REVIEW_EXPERT_TOKEN")
	contributor, contributorToken := getenv("OKB_REVIEW_CONTRIBUTOR_ACTOR"), getenv("OKB_REVIEW_CONTRIBUTOR_TOKEN")
	if expert == "" && expertToken == "" && contributor == "" && contributorToken == "" {
		addr := envOr(getenv, "OKB_LISTEN", "127.0.0.1:18090")
		if ap, err := netip.ParseAddrPort(addr); err == nil && ap.Addr().Unmap().IsLoopback() && ap.Addr().Zone() == "" {
			return addr, handler.NewLocalWorkbenchAuth(), nil
		}
	}
	auth, err := handler.NewReviewAuth(expert, expertToken, contributor, contributorToken)
	return envOr(getenv, "OKB_LISTEN", ":18090"), auth, err
}

func serve(ctx context.Context, getenv func(string) string, listen func(string, string) (net.Listener, error), output io.Writer) error {
	addr, auth, err := reviewSettings(getenv)
	if err != nil {
		return err
	}
	// 1. 数据库连接（独立知识库，不与拓扑库共享）
	driver := envOr(getenv, "OKB_DB_DRIVER", "mysql")
	db, err := openDB(driver, getenv)
	if err != nil {
		return fmt.Errorf("open db: %w", err)
	}

	pool, err := db.DB()
	if err != nil {
		return err
	}
	defer pool.Close()

	// 2. 建表（开发/测试；生产 MySQL 可先执行 migrations 脚本再以 OKB_AUTO_MIGRATE=false 启动）
	autoMigrate := envOr(getenv, "OKB_AUTO_MIGRATE", "true") == "true"
	store, err := repository.New(db, autoMigrate)
	if err != nil {
		return fmt.Errorf("init store: %w", err)
	}

	// 3. 装配 service（模型提取器：未配置真实模型时使用 FakeExtract，仅限开发）
	svc := service.New(store, nil, service.DefaultConfig())

	// 4. HTTP（治理接口单独授权）
	mux := http.NewServeMux()
	handler.NewWithReviewAuth(svc, auth).Routes(mux)
	ln, err := listen("tcp", addr)
	if err != nil {
		return fmt.Errorf("listen: %w", err)
	}
	defer ln.Close()
	srv := &http.Server{Addr: addr, Handler: mux, ReadHeaderTimeout: 10 * time.Second}

	done := make(chan error, 1)
	go func() { done <- srv.Serve(ln) }()
	fmt.Fprintf(output, "okb-server listening on %s (driver=%s, fake-extractor=on)\n", addr, driver)
	select {
	case err := <-done:
		return err
	case <-ctx.Done():
		shutdown, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		return srv.Shutdown(shutdown)
	}
}

// openDB 独立知识库连接。
func openDB(driver string, getenv func(string) string) (*gorm.DB, error) {
	switch driver {
	case "mysql":
		dsn := getenv("OKB_MYSQL_DSN")
		if dsn == "" {
			// 开发默认：本机独立 okb 库（与拓扑库隔离）
			dsn = "root:123456@tcp(127.0.0.1:3306)/okb?charset=utf8mb4&parseTime=True&loc=Local"
		}
		return gorm.Open(mysql.Open(dsn), &gorm.Config{Logger: logger.Default.LogMode(logger.Warn)})
	case "sqlite":
		path := envOr(getenv, "OKB_SQLITE_PATH", "file::memory:?cache=shared")
		return gorm.Open(sqlite.Open(path), &gorm.Config{Logger: logger.Default.LogMode(logger.Warn)})
	default:
		return nil, fmt.Errorf("unknown driver %q (expect sqlite/mysql)", driver)
	}
}

func envOr(getenv func(string) string, key, def string) string {
	if v := getenv(key); v != "" {
		return v
	}
	return def
}
