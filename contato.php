<?php
// Home contact form (Divi markup, frozen). Divi's JS posts here and swaps in "#et_pb_contact_form_0 > *".
$to = 'contato@danielalefebvre.com.br';

function reply($html) {
    $ajax = ($_SERVER['HTTP_X_REQUESTED_WITH'] ?? '') !== '';
    if (!$ajax) {  // plain form post (no JS): go back to the page that sent it
        $back = parse_url($_SERVER['HTTP_REFERER'] ?? '/', PHP_URL_PATH) ?: '/';
        $ok = strpos($html, 'et_pb_contact_error_text') === false;
        header('Location: ' . $back . ($ok ? '?enviado=1' : '?erro=1'));
        exit;
    }
    header('Content-Type: text/html; charset=utf-8');
    echo '<div id="et_pb_contact_form_0"><div class="et-pb-contact-message">' . $html . '</div></div>';
    exit;
}

if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    header('Location: /');
    exit;
}

if (($_POST['site'] ?? '') !== '') {  // hidden field only bots fill
    reply('<p>Obrigado por entrar em contato</p>');
}

$name = trim(strip_tags($_POST['et_pb_contact_name_0'] ?? ''));
$email = trim($_POST['et_pb_contact_email_0'] ?? '');
$message = trim(strip_tags($_POST['et_pb_contact_message_0'] ?? ''));

if ($name === '' || $message === '' || !filter_var($email, FILTER_VALIDATE_EMAIL)
    || mb_strlen($name) > 120 || mb_strlen($message) > 5000) {
    reply('<p class="et_pb_contact_error_text">Confira nome, e-mail e mensagem e tente de novo.</p>');
}

$name = preg_replace('/[\r\n]+/', ' ', $name);
$subject = '=?UTF-8?B?' . base64_encode("Contato pelo site: $name") . '?=';
$headers = "From: Site Daniela Lefebvre <site@danielalefebvre.com.br>\r\n"
         . "Reply-To: $email\r\n"
         . "Content-Type: text/plain; charset=utf-8\r\n";
$body = "Nome: $name\nE-mail: $email\n\n$message\n";

if (!mail($to, $subject, $body, $headers)) {
    reply('<p class="et_pb_contact_error_text">Não consegui enviar agora. Tente pelo WhatsApp.</p>');
}
reply('<p>Obrigado por entrar em contato</p>');
